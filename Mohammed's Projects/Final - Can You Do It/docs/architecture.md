# Architecture

How a message travels through the pet (Stage 1). GitHub draws the diagrams below.

```mermaid
flowchart LR
    U["You<br/>(web MQTT client or<br/>tests/send_command.py)"]
    B[("test.mosquitto.org<br/>websockets :8080")]
    subgraph Pet ["pet.py (laptop now, UNO Q later)"]
        P["paho thread<br/>on_message"]
        Q[["commands<br/>queue"]]
        M["main thread<br/>run_command()"]
        W{"SKILLS<br/>whitelist"}
        H["hardware.py<br/>FakeMatrix / RealMatrix"]
        S["status thread<br/>every 5 s"]
    end
    U -- "ME193/q/mohammed/cmd" --> B --> P --> Q --> M --> W
    W -- "on the list" --> H
    W -- "not on the list" --> R["confused face +<br/>polite refusal"]
    M -- "ME193/q/mohammed<br/>I am done / refusal" --> B
    S -- "ME193/q/mohammed/status<br/>(retained)" --> B
    B -- "replies + status" --> U
```

## Where the LLM goes later

```mermaid
flowchart LR
    E["plain English<br/>'say hi to me'"] --> L["on-device LLM"] --> C["command string<br/>'text: Hi'"] --> W{"SKILLS<br/>whitelist"} --> K["skill"]
```

The model only produces a command string. The same whitelist check that
guards typed commands guards the model's output, so a wrong or tricked model
still can't run anything outside `SKILLS`.

With a model (`--llm qwen`), each message goes:

```mermaid
flowchart TD
    A["message"] --> B{"already a valid<br/>command?"}
    B -- yes --> W{"SKILLS<br/>whitelist"}
    B -- no --> C["model + grammar<br/>(status: thinking)"]
    C --> D{"confidence"}
    D -- "below 0.2" --> U["treated as unknown"] --> W
    D -- "0.2 to 0.5" --> Q["Did you mean ...?<br/>(yes / no / new message / 30 s timeout)"]
    D -- "0.5 or more" --> W
    W -- "on the list" --> R["show it, reply I am done"]
    W -- "not on the list" --> X["confused face +<br/>polite refusal"]
```

## Status and the Last Will

| Situation | What `ME193/q/mohammed/status` shows |
|---|---|
| Pet running | `{"state": "idle", "thinking" or "busy", "face": ..., "last_command": ..., "understood_as": ..., "waiting_for": ...}` every 5 s, when thinking starts, and after each message |
| Ctrl+C | the pet publishes `{"state": "offline", ...}` itself before disconnecting |
| Crash, Wi-Fi lost, power cut | the broker publishes the Last Will `{"state": "offline"}` about 20 s later |

All of these are retained, so whoever subscribes later sees the newest one.
