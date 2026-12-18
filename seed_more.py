"""Compatibility alias: new seed requires an empty database, protecting real data."""
if __name__ == "__main__":
    import runpy
    runpy.run_module("seed_fresh", run_name="__main__")
