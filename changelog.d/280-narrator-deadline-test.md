### Fixed

- For contributors, the Python test that checks both review branches share one narrator deadline no longer fails at random on slow or busy machines: the stalled narrator call moves the event loop clock past a long budget instead of racing a 0.1 s wall-clock deadline.
