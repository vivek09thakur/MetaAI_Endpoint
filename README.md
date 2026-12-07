# Meta AI endpoint

A small local service that makes Meta AI's website answer like an OpenAI-style chat endpoint, so any tool that can talk to OpenAI can talk to it.

    http://127.0.0.1:8011/v1        model name: meta-ai

It drives a hidden Chrome window that is logged in to meta.ai with your cookies. It is unofficial, it is against Meta's terms of use, and it only listens on this computer.

## Start it

    .\start.ps1

Leave that window open. The first request takes about a minute while the browser starts; after that a reply takes about 10 to 25 seconds. To test it without starting the service:

    .\start.ps1 -Check

## Use it

Point any OpenAI-compatible client at the address above. No key is needed unless you set `ENDPOINT_KEY` in `.env`.

    curl http://127.0.0.1:8011/v1/chat/completions -H "Content-Type: application/json" -d "{\"model\":\"meta-ai\",\"messages\":[{\"role\":\"user\",\"content\":\"Say hello\"}]}"

Python with the `openai` package:

    from openai import OpenAI
    client = OpenAI(base_url="http://127.0.0.1:8011/v1", api_key="unused")
    reply = client.chat.completions.create(model="meta-ai", messages=[{"role": "user", "content": "Say hello"}])
    print(reply.choices[0].message.content)

As environment variables, for tools that read them:

    OPENAI_BASE_URL=http://127.0.0.1:8011/v1
    OPENAI_API_KEY=unused

Other addresses: `GET /healthz` shows whether it is working and the last error; `GET /v1/models` lists the one model.

## What it does to stay dependable

- Answers one request at a time, each in a fresh chat, so one request never leaks into the next.
- Switches Meta AI to its Instant mode and waits until the page marks the reply as finished, so replies are not cut short.
- If the browser stops responding, it restarts it and tries the request once more.
- With `"response_format": {"type": "json_object"}` it asks for JSON only and removes code fences from the reply.
- Writes one line per request to `endpoint.log` (time taken and sizes, never the text).

## What it cannot promise

- **It stops when the cookies expire.** Requests then fail with a 401 that says so. Copy fresh `datr` and `ecto_1_sess` values into `.env` (the file explains how) and start it again.
- **It breaks when Meta changes its page.** The service finds the chat box and the replies by markers in Meta's page. If Meta renames them, requests time out until `server.py` is updated.
- **Answers can differ from one run to the next.** `temperature`, `max_tokens` and other settings are ignored because the website has no such controls.
- **No token counts.** Responses carry no `usage` field.
- **One prompt is at most 28,000 characters**, and Meta may slow down or block an account that sends many requests.
- Nothing measured through it should be reported as the speed or quality of a real model endpoint.

## Set up on another computer

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    npm install
    .\node_modules\.bin\agent-browser.cmd install

Then fill in `.env`. To remove everything, delete this folder and `C:\Users\<you>\.agent-browser`.
