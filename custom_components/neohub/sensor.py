"""Sensor platform for DSC Neo integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SIGNAL_CONNECTION_STATE, SIGNAL_STATE_UPDATED
from .coordinator import DELAY_TYPES, NeoHubCoordinator
from .pyneohub.client import CAPABILITY_PARTITION_DELAY

DELAY_NONE = "none"
DELAY_OPTIONS = [*DELAY_TYPES, DELAY_NONE]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up DSC Neo sensor entities."""
    coordinator: NeoHubCoordinator = hass.data[DOMAIN][entry.entry_id]

    # A "delay" sensor per partition, with the same rules as the trouble
    # sensor in binary_sensor.py: only for partitions that get an alarm
    # panel entity at setup, created when NeoHub lists the "partition_delay"
    # capability (from the setup state, or from the first full_state that
    # lists it), named after the setup-time partition names, and added
    # disabled when the partition's alarm panel entity is disabled.
    delay_sensors: set[tuple[str, int]] = set()
    registry = er.async_get(hass)
    setup_names: dict[tuple[str, int], str] = {
        (session_id, partition["partition_number"]): partition.get(
            "name", f"Partition {partition['partition_number']}"
        )
        for session_id, session in coordinator.state.items()
        for partition in session.get("partitions", [])
        if partition.get("partition_number") is not None
    }

    @callback
    def _alarm_enabled(key: tuple[str, int]) -> bool:
        alarm_entity_id = registry.async_get_entity_id(
            "alarm_control_panel", DOMAIN, f"{key[0]}_partition_{key[1]}"
        )
        alarm_entry = registry.async_get(alarm_entity_id) if alarm_entity_id else None
        return alarm_entry is None or not alarm_entry.disabled

    @callback
    def _new_entities() -> list[SensorEntity]:
        if CAPABILITY_PARTITION_DELAY not in coordinator.client.capabilities:
            return []
        new: list[SensorEntity] = []
        for session_id, session in coordinator.state.items():
            session_name = session.get("name", f"DSC Neo {session_id}")
            for partition in session.get("partitions", []):
                key = (session_id, partition.get("partition_number"))
                if key not in setup_names or key in delay_sensors:
                    continue
                delay_sensors.add(key)
                new.append(
                    DscPartitionDelaySensor(
                        coordinator=coordinator,
                        session_id=session_id,
                        session_name=session_name,
                        partition_number=key[1],
                        partition_name=setup_names[key],
                        enabled_default=_alarm_enabled(key),
                    )
                )
        return new

    async_add_entities(_new_entities())

    @callback
    def _handle_full_state(_data: dict[str, Any]) -> None:
        if new := _new_entities():
            async_add_entities(new)

    entry.async_on_unload(
        coordinator.client.register_full_state_callback(_handle_full_state)
    )


class DscPartitionDelaySensor(SensorEntity):
    """The exit or entry delay that runs on a DSC Neo partition.

    State "exit", "entry" or "none". The attributes are "seconds" (the last
    duration the panel reported), "urgent" (the delay is in its last
    seconds) and "audible" (the panel sounds the delay; None when the panel
    does not tell it). The alarm panel entity does not change.
    """

    _attr_has_entity_name = True
    _attr_translation_key = "delay"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = DELAY_OPTIONS

    def __init__(
        self,
        coordinator: NeoHubCoordinator,
        session_id: str,
        session_name: str,
        partition_number: int,
        partition_name: str,
        enabled_default: bool = True,
    ) -> None:
        """Initialize the sensor entity."""
        self._coordinator = coordinator
        self._session_id = session_id
        self._partition_number = partition_number
        self._attr_unique_id = f"{session_id}_partition_{partition_number}_delay"
        self._attr_entity_registry_enabled_default = enabled_default
        self._attr_translation_placeholders = {"partition": partition_name}
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, session_id)},
            name=session_name,
            manufacturer="DSC",
            model="Neo",
        )

    @property
    def native_value(self) -> str:
        """Return the delay that runs: "exit", "entry" or "none"."""
        delay = self._coordinator.partition_delay(
            self._session_id, self._partition_number
        )
        return delay["type"] or DELAY_NONE

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the delay's duration and its urgent and audible flags."""
        delay = self._coordinator.partition_delay(
            self._session_id, self._partition_number
        )
        return {
            "seconds": delay["seconds"],
            "urgent": delay["urgent"],
            "audible": delay["audible"],
        }

    @property
    def available(self) -> bool:
        """Return True if the entity is available."""
        return self._coordinator.connected

    async def async_added_to_hass(self) -> None:
        """Register dispatch listeners when added to hass."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                f"{SIGNAL_STATE_UPDATED}_partition_{self._session_id}_{self._partition_number}",
                self._handle_update,
            )
        )
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_CONNECTION_STATE,
                self._handle_connection_state,
            )
        )

    @callback
    def _handle_update(self, data: dict[str, Any]) -> None:
        """Handle a partition state update (full_state or partition_update)."""
        self.async_write_ha_state()

    @callback
    def _handle_connection_state(self, connected: bool) -> None:
        """Handle a connection state change."""
        self.async_write_ha_state()
