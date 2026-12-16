"""Entry point for the server PC (this file becomes lms-server.exe).

    lms-server.exe                  -> start the server on port 80 (address: http://<server-ip>)
    lms-server.exe init-db          -> create the database
    lms-server.exe create-manager   -> create an Exam Manager account
    lms-server.exe backup           -> back up the database now
"""

import sys


def main() -> None:
    if len(sys.argv) > 1:
        from backend.app.cli import main as cli_main

        cli_main(sys.argv[1:])
        return

    import uvicorn

    from backend.app import config
    from backend.app.main import app

    uvicorn.run(app, host=config.HOST, port=config.PORT)


if __name__ == "__main__":
    main()
