# pyneohub

Python library for NeoHub - WebSocket bridge for DSC Neo alarm panels.

## Features

- Async WebSocket client
- Automatic reconnection with exponential backoff
- Callback-based event system
- No Home Assistant dependencies
- Full type hints

## Installation

```bash
pip install pyneohub
```

## Usage

```python
import asyncio
from pyneohub import NeoHubClient

async def main():
    client = NeoHubClient(
        host="192.168.1.100",
        port=8080,
        ssl=False,
        access_token="your_token_here"
    )
    
    # Register callbacks
    def on_connect():
        print("Connected!")
    
    def on_full_state(data):
        print(f"Received full state: {data}")
    
    def on_partition_update(data):
        print(f"Partition update: {data}")
    
    def on_zone_update(data):
        print(f"Zone update: {data}")
    
    client.register_connection_callback(on_connect)
    client.register_full_state_callback(on_full_state)
    client.register_partition_update_callback(on_partition_update)
    client.register_zone_update_callback(on_zone_update)
    
    # Connect
    try:
        await client.connect()
    except Exception as err:
        print(f"Connection failed: {err}")
        return
    
    # Wait for state
    await asyncio.sleep(2)
    
    # Send commands
    await client.arm_away("session_id", partition_number=1, code="1234")
    
    # Keep running
    await asyncio.sleep(60)
    
    # Disconnect
    await client.disconnect()

if __name__ == "__main__":
    asyncio.run(main())
```

## API Reference

### NeoHubClient

#### Constructor

```python
NeoHubClient(
    host: str,
    port: int,
    *,
    ssl: bool = False,
    access_token: str | None = None
)
```

#### Properties

- `connected: bool` - Connection status
- `state: dict[str, Any]` - Current state keyed by session_id. Each partition holds the keys NeoHub sends (`status`, and with a newer NeoHub `ready`, `troubles`, `trouble_types`, `siren`, `alarm_memory` and the delay keys `delay_type`, `delay_seconds`, `delay_urgent` and `delay_audible`, see `PARTITION_DELAY_KEYS`); a `partition_update` overwrites only the keys it carries, also with `None` when NeoHub sends `null`. With a NeoHub that reports keypad alarms, each session also holds `last_keypad_alarm`, which a `keypad_alarm` message updates
- `capabilities: frozenset[str]` - Capabilities NeoHub listed in the last `full_state` of the current connection (empty while disconnected or with an older NeoHub)

#### Methods

##### Connection Management

- `async connect() -> bool` - Connect to the WebSocket server. Raises `DscNeoConnectionError` on failure.
- `async disconnect() -> None` - Disconnect from the server

##### Callback Registration

All registration methods return an unregister function.

- `register_connection_callback(callback: Callable[[], None])` - Called on connect
- `register_disconnection_callback(callback: Callable[[], None])` - Called on disconnect
- `register_full_state_callback(callback: Callable[[dict], None])` - Called on full_state message
- `register_partition_update_callback(callback: Callable[[dict], None])` - Called on partition updates
- `register_zone_update_callback(callback: Callable[[dict], None])` - Called on zone updates
- `register_keypad_alarm_callback(callback: Callable[[dict], None])` - Called on `keypad_alarm` messages (a NeoHub that lists `keypad_alarms`); the message has `session_id`, `partition`, `alarm_type`, `code` and `time`
- `register_arm_disarm_callback(callback: Callable[[dict], None])` - Called on `arm_disarm` messages (a NeoHub that lists `arm_disarm_events`): a partition was armed or disarmed. The message has `session_id`, `partition`, `action`, `mode`, `method`, `user`, `user_label` and `time`, and is passed on unchecked. It is live only: nothing is kept in `state`, and the client never logs it, because it carries a user's name
- `register_error_callback(callback: Callable[[str], None])` - Called on server errors

##### Commands

- `async arm_away(session_id: str, partition_number: int, code: str | None = None)`
- `async arm_home(session_id: str, partition_number: int, code: str | None = None)`
- `async arm_night(session_id: str, partition_number: int, code: str | None = None)`
- `async arm_home_instant(session_id: str, partition_number: int, code: str | None = None)` - Stay arm with no entry delay
- `async arm_away_instant(session_id: str, partition_number: int, code: str | None = None)` - Away arm with no entry delay
- `async disarm(session_id: str, partition_number: int, code: str | None = None)`

The `*_instant` commands need a NeoHub build that supports the `arm_home_instant` / `arm_away_instant` messages; older builds reply with an `error` message.

- `async activate_fap(session_id: str, partition: int, fap_type: str)` - **Experimental, triggers a REAL alarm** (Fire, Auxiliary or Panic, like the keypad keys; a monitored panel reports it to the central station). `fap_type` is exactly `"fire"`, `"auxiliary"` or `"panic"` (`FAP_TYPES`). It needs a NeoHub that lists the `"fap"` capability (FAP commands turned on in NeoHub's settings) and raises `NeoHubCommandError` without sending anything otherwise; invalid arguments raise `ValueError` without sending anything. It is sent once, never retried, and waits for the `command_result` like the commands above; if no result arrives, `NeoHubCommandUnconfirmedError` says that the alarm may still have been triggered.

##### Command results

If the last `full_state` of the current connection lists `"command_result"` in `capabilities`, every command carries a `request_id` and waits up to 10 seconds (`COMMAND_RESULT_TIMEOUT`) for NeoHub's matching `command_result`:

- Success: the method returns.
- Failure reported by NeoHub: it raises `NeoHubCommandError`. `code` is the numeric code NeoHub reported when the panel rejected the command, otherwise `None`. `code_kind` says what kind of code it is: `"response"` (the panel's response code; for an arm command, `1` means the partition is not ready to arm, for example because a zone is open) or `"nack"` (a NACK from the panel interface; NACK codes have other meanings, NACK `1` is not "not ready"). `code_kind` is `None` when NeoHub reports no code, and with an older NeoHub that does not send `code_kind` (it only reports response codes). `message` is NeoHub's description.
- No result within the timeout, the connection drops while waiting, or the command could not be sent: it raises `NeoHubCommandUnconfirmedError` (a subclass of `NeoHubCommandError`, `code` is `None`). The panel may still have carried out the command.

With an older NeoHub that lists no capabilities, commands are sent exactly as before (no `request_id`), the method returns as soon as the command is sent, and a failure only shows up as an `error` message. The `capabilities` property returns the capabilities of the current connection; it is empty while disconnected.

## License

MIT
