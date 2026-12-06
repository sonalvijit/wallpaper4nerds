from downloader.instaloader_engine import InstaloaderEngine

def get_engine():
    # Future: select an implementation from configuration.
    return InstaloaderEngine()
