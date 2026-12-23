"""Run from Deploy.cmd on Windows or inside a venv with modal==1.7.1."""

import getpass
import json
import subprocess
import sys
import urllib.request
import urllib.error
import webbrowser
from pathlib import Path
import os


def login():
    cmd = [sys.executable, "-m", "modal", "token"]
    if subprocess.run(
        cmd + ["info"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    ).returncode:
        print("Sign into your own Modal workspace in the browser window that opens.")
        subprocess.run(cmd + ["new", "--verify"], check=True)


def configure():
    import modal
    from modal_app import SECRET

    print("Use a NEW key from https://aistudio.google.com/apikey .")
    print(
        "Your key is hidden as you type. It goes to Modal Secrets, never into the website code."
    )
    key = getpass.getpass(
        "New Gemini API key (Enter reuses a previously configured Modal secret): "
    ).strip()
    if key:
        if len(key) < 20 or any(x.isspace() for x in key):
            raise SystemExit(
                "Invalid key format. Paste only the key, without quotes or GOOGLE_API_KEY=."
            )
        values = {"GOOGLE_API_KEY": key}
        try:
            modal.Secret.objects.create(SECRET, values)
        except modal.exception.AlreadyExistsError:
            if (
                input(
                    "Replace the Gemini key in the existing LectureLens secret? [y/N] "
                ).lower()
                != "y"
            ):
                raise SystemExit("Stopped before replacing the key.")
            modal.Secret.from_name(SECRET).update(values)
        except Exception:
            raise SystemExit(
                "Could not create the secret. Check your Modal login and permissions."
            ) from None
    modal.Secret.from_name(SECRET, required_keys=["GOOGLE_API_KEY"]).hydrate()


def check(url):
    # This call exercises the saved board, the actual Gemini model and citations.
    sample = {
        "youtube_url": "XB4MIexjvY0",
        "timestamp": 340,
        "board": True,
        "question": "Why does the crossed-out value at vertex 3 change? Use the board and cite the relevant transcript source.",
    }
    request = urllib.request.Request(
        url.rstrip("/") + "/api/ask",
        data=json.dumps(sample).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=170) as response:
        result = json.load(response)
    return bool(
        result.get("answer")
        and any("XB4MIexjvY0&t=" in s["url"] for s in result.get("sources", []))
    )


def main():
    root = Path(__file__).resolve().parent
    os.chdir(root)
    if not (root / "modal_app.py").is_file() or not (root / "web/index.html").is_file():
        raise SystemExit("Extract the whole deployment ZIP first, then run Deploy.cmd.")
    print(
        "Publishes or updates "
        + "lecturelens-rag"
        + " on Modal. Anyone with the URL can use your API quota."
    )
    print(
        "This includes two lecture examples. Hosting and Gemini usage may incur charges."
    )
    print(
        "Check your budgets before continuing. The final test sends one example question and screenshot to Gemini."
    )
    if input(
        "Publish this website on your Modal account? [y/N] "
    ).strip().lower() not in ("y", "yes"):
        print("Cancelled. Nothing has been published.")
        return
    login()
    # Read the profile only after the browser login has updated the local credentials.
    import modal
    from modal_app import app, NAME, FILES

    if not all((root / f).is_file() for f in FILES):
        raise SystemExit("Incomplete folder. Extract the entire ZIP first.")
    configure()
    print(
        "Building the Python image. The first build downloads PyTorch and MiniLM and can take several minutes."
    )
    with modal.enable_output():
        app.deploy()
    url = modal.Function.from_name(NAME, "website").get_web_url()
    if not url:
        raise SystemExit("Check the web endpoint on your Modal dashboard.")
    print("\nWebsite URL:", url, flush=True)
    print("Testing the screenshot question with the deployed server...")
    try:
        if check(url):
            print(
                "Passed. The website returned an answer with a timestamped lecture reference."
            )
        else:
            print(
                "The model returned no valid citation. Test another question before sharing."
            )
    except urllib.error.HTTPError as exc:
        print("Website published but the test returned HTTP", exc.code)
        try:
            print(json.load(exc).get("detail", "Check the Modal logs."))
        except (ValueError, AttributeError):
            print("Check the Modal logs.")
    except Exception:
        print("The live test was inconclusive. Check the website before sharing.")
    webbrowser.open(url)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Interrupted. Check your Modal dashboard before retrying.")
        sys.exit(1)
    except Exception as error:
        print(
            "Setup stopped ("
            + type(error).__name__
            + "). Check login, secrets, build output and workspace limits."
        )
        sys.exit(1)
