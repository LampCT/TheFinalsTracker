import sys
if len(sys.argv) == 1:  # double-clicked: install (again, if the folder moved), and keep the window open to read the result
    import traceback, install
    try: install.main("install", [])
    except Exception: traceback.print_exc()
    input("\nPress Enter to close")
elif sys.argv[1] in ("install", "uninstall"):
    import install; install.main(sys.argv[1], sys.argv[2:])
else:
    import watch; watch.main()
