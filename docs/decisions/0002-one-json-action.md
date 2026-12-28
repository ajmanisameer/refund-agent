# 2. The model answers with one JSON action

**State:** live

Each turn the model sends one small JSON object, and Pydantic checks it. If it's wrong, the model is told and tries again, up to six steps.

**Turned down: an agent framework.** There are three actions and one loop. The loop is short enough to read in a minute, and a framework would hide the part worth reading.

**Turned down: each provider's own tool calling.** It works well, but the format differs between providers and small local models are uneven at it. Plain JSON runs on a free model on a laptop.

**What it costs:** no parallel actions and no streaming.
