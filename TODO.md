# TODO

## Shutter calibration (FFC) freezes

About once a minute the camera clicks and the video freezes for a fraction of a
second. This is very likely flat-field correction: a shutter paddle closes in front
of the sensor while the camera recalibrates each pixel's offset, and the ECU keeps
re-sending the last frame until it reopens.

- [ ] **Measure it.** Record a few minutes with `--dump`, then find the gaps in unique
      frames: when each pause happens and how long it lasts. Check the gaps line up
      with the clicks and whether they get further apart as the camera warms up.
- [ ] **Show a "calibrating" label** in the viewer and the handheld UI when no new
      unique frame has arrived for more than about 200 ms, so the freeze doesn't look
      like a hang. Use the timing from the measurement to pick the threshold.
- [ ] (Later, maybe) Find out whether the ECU accepts commands to trigger or schedule
      calibration. This is the "bulk OUT" open question in `docs/PROTOCOL.md`, left
      untested on purpose.
