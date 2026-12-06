"""Compatibility launcher for existing Windows tasks and service units."""
if __package__:
    from .run import main
else:
    from run import main

if __name__ == "__main__":
    main()
