from ui.explorer_window import SmartNASExplorer
from simulator.weak_router import start_router_in_background

if __name__ == "__main__":
    app = SmartNASExplorer()
    app.mainloop()