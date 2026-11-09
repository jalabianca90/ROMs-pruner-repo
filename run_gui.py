import sys
import webbrowser
import threading
import time
import uvicorn
from web.server import app

def open_browser(url: str, delay: float = 1.2):
    time.sleep(delay)
    print(f"\nOpening {url} in your default browser...")
    webbrowser.open(url)

def main():
    host = "127.0.0.1"
    port = 8000
    url = f"http://{host}:{port}"

    print("==================================================")
    print("      ROMs Curation & Pruning Suite (GUI)         ")
    print("==================================================")
    print(f"Starting local server at: {url}")
    print("Press Ctrl+C in this terminal to stop the application.")
    print("==================================================")

    # Launch browser automatically in a background timer
    threading.Thread(target=open_browser, args=(url,), daemon=True).start()

    # Start Uvicorn
    uvicorn.run(app, host=host, port=port, log_level="info")

if __name__ == "__main__":
    main()
