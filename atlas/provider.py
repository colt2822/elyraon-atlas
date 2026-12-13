import os, json, re
from pathlib import Path
from urllib.request import Request, build_opener, HTTPRedirectHandler


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def call(prompt=None):
    key = os.getenv("DEEPSEEK_API_KEY")
    if not key:
        path = Path.home() / ".hermes/profiles/agent-office/.env"
        key = (
            re.search(
                r"^(?:export )?DEEPSEEK_API_KEY\s*=\s*(.*)", path.read_text(), re.M
            )[1]
            .strip()
            .strip('"\x27')
        )
    data = (
        None
        if prompt is None
        else json.dumps(
            dict(
                model=os.getenv("ATLAS_MODEL", "deepseek-flash"),
                messages=[dict(role="user", content=prompt)],
                max_tokens=3500,
                thinking={"type": "disabled"},
            )
        ).encode()
    )
    req = Request(
        "https://api.deepseek.com/"
        + ("models" if data is None else "chat/completions"),
        data,
        {"Authorization": "Bearer " + key, "Content-Type": "application/json"},
    )
    with build_opener(NoRedirect).open(req, timeout=100) as response:
        result = json.load(response)
    return (
        result["choices"][0]["message"]["content"]
        if data
        else [x["id"] for x in result["data"]]
    )
