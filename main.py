import sys

if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "--share" and sys.argv[2] in ("on", "off", "restart"):
        from app.sharing import main
        main(sys.argv[2], sys.argv[3], *sys.argv[4:])
    else:
        from app.ui import App
        App().mainloop()
