import sys

if __name__ == "__main__":
    if len(sys.argv) > 1:
        from .pipeline import main

        main()
    else:
        from .aegis_gui import launch_gui

        launch_gui()
