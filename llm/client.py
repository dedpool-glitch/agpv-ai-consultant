import time

import requests

DEFAULT_MODEL = "llama4:latest"
RATE_LIMIT_WAITS = (15, 30, 60)   # seconds to wait before each retry after "Rate limit exceeded"


def call_llm(messages,api_key,model=DEFAULT_MODEL,temperature=None):
    url="https://genai.rcac.purdue.edu/api/chat/completions"

    headers={
        "Authorization":f"Bearer {api_key}",
        "Content-Type":"application/json"
    }

    body={
        "model":model,
        "messages":messages,
        "stream":False
    }
    if temperature is not None:
        body["temperature"] = temperature

    for wait in (*RATE_LIMIT_WAITS, None):
        response=requests.post(url,headers=headers,json=body,timeout=120)
        if response.ok or wait is None or "rate limit" not in response.text.lower():
            break
        time.sleep(wait)
    if not response.ok:
        # keep the server's reason (e.g. rate limit, bad model name) in the error
        raise requests.HTTPError(
            f"{response.status_code} {response.reason}: {response.text[:300]}",
            response=response)

    return response.json()["choices"][0]["message"]["content"]
