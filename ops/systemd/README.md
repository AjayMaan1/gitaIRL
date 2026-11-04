# GitaIRL ops: systemd timers (HLD §10, §15 Phase 0)

Single host, no daemon. Each job is a `oneshot` service triggered by a `.timer`. Install as **user**
units (recommended — no root needed) under `~/.config/systemd/user/`, or drop the `[Install]`
`WantedBy=default.target` → `multi-user.target` and install system-wide under `/etc/systemd/system/`.

```bash
mkdir -p ~/.config/systemd/user
cp ops/systemd/*.service ops/systemd/*.timer ~/.config/systemd/user/
# edit the WorkingDirectory= and the venv python path in each .service first
systemctl --user daemon-reload
systemctl --user enable --now gitairl-run.timer gitairl-publish-slot.timer \
  gitairl-collect-insights.timer gitairl-collect-comments.timer \
  gitairl-collect-account.timer gitairl-collect-peers.timer gitairl-qualify.timer \
  gitairl-learn-nightly.timer gitairl-learn-weekly.timer
loginctl enable-linger "$USER"   # so user timers run without an active login session
```

| Unit | Schedule | Runs |
|---|---|---|
| `gitairl-qualify.timer` | 02:00 daily | `ops/refresh_qualification.py` — re-qualify every gate role |
| `gitairl-collect-account.timer` | 02:15 daily | `collect/account.py` |
| `gitairl-run.timer` | 03:00 daily | `ops/run_daily.sh` (produce → enqueue publish → collect_qa) |
| `gitairl-collect-peers.timer` | 04:00 daily | `collect/peers.py --sweep` |
| `gitairl-publish-slot.timer` | every 5 min | `ops/publish_slot_tick.py` — posts due queue entries |
| `gitairl-collect-insights.timer` | every 5 min | `collect/insights.py --sweep` — due horizons only |
| `gitairl-collect-comments.timer` | every 30 min | `collect/comments.py --sweep` |
| `gitairl-learn-nightly.timer` | 23:30 daily | `learn/run.py --nightly` — rewards → L1 posteriors + admissibility → Playbook (Class 0) |
| `gitairl-learn-weekly.timer` | Sunday 05:00 | `learn/run.py --weekly` — L3 guidance, L4 exemplars, insight report |

Check status / logs: `systemctl --user status gitairl-run.timer`, `journalctl --user -u gitairl-run.service -n 100`.

Emergency stop (HLD §7 kill switch): `python3 scripts/guard.py kill-on --reason "..."` — `gitairl-run`
and `gitairl-publish-slot` will then hold every post; generation/QA can still run for review.
