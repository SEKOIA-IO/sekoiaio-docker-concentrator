# Changelog

All notable changes with sekoiaio concentrator will be documented in this file.

## [3.0.0]

- **Breaking:** the image is built on the official rsyslog image (`rsyslog/rsyslog-minimal`, Ubuntu 24.04 with the rsyslog project's packages) instead of `ubuntu:26.04`. Each build upgrades rsyslog and librelp to the latest release of the project (rsyslog 8.2612.1 and librelp 2.0.0 today, instead of 8.2512.0 and 1.12.0).
- **Breaking:** the image no longer ships a sample `intakes.yaml`: without one mounted at `/intakes.yaml`, the container stops with an error.
- The configuration generator runs on Python 3.15, installed with its dependencies by uv from `uv.lock`, instead of the distribution's Python 3.12 packages.
- The base image is pinned by digest and updated by Dependabot pull requests. The weekly build runs the integration tests on the new image and publishes it only if they pass.
- **Breaking:** the image no longer downloads `SEKOIA-IO-intake.pem` from app.sekoia.io at build time. By default, the syslog output, like the RELP output, now trusts the system certificate authorities (`/etc/ssl/certs/ca-certificates.crt`), which each build updates; that file only held ISRG Root X1 and R3, an intermediate that expired in September 2025. A PEM file mounted at `/SEKOIA-IO-intake.pem` still replaces them, now for both outputs (the RELP output ignored it in 2.x), and the startup log shows the file in use. The image no longer installs `wget`: images built `FROM` this one that use it must install it.
- **Breaking:** the Forwarder checks its environment variables and `intakes.yaml` at startup, against `forwarder.yaml`, which also generates the reference in `docs/configuration.md`. An unknown field, an invalid value, a missing `protocol` or `port`, a field other than `name`, `intake_key`, `queue_size` and `stats` on a `stats` entry, two intakes with the same name or listening on the same port, an unknown `REGION`, or `REGION=OTHER` without `ENDPOINT` now stop the container with one `ERROR:` line per problem, instead of being ignored or failing later in rsyslog.
- `RELP_OUTPUT=false` (or `0`, `no`, `off`) now keeps syslog: any non-empty value used to turn RELP on. Values other than `true`, `false`, `1`, `0`, `yes`, `no`, `on`, `off` (such as `enabled`) now stop the container. `DISK_SPACE` takes digits and an optional rsyslog size suffix (`k`, `m`, `g`, `t`, `p`, `e` or their capitals): spellings like `180GB` or `1.5g` now stop the container. `debug`, `stats` and `relp_output` take YAML booleans only.
- The intake queues no longer slow TCP and TLS sources down at 70% (`queue.lightDelayMark="0"`, as in 2.7.16): rsyslog only starts storing on disk at 90%, so with a TCP source the queue stayed at 70% and nothing was forwarded while the intake did not take the messages of one connection. The queues now fill up, spill to disk, and a TCP source is slowed down only once the queue and its `DISK_SPACE` are full.
- The syslog outputs (TCP/TLS to the intake, and the Forwarder monitoring) set `tcp_user_timeout` to 60 seconds. When the intake acknowledges but stops reading, the output used to block in silence for hours with its queue growing; now the kernel aborts the connection when the intake has taken no data for 60 seconds, rsyslog logs the error, reconnects and resends from its queue. The messages that sat in the kernel send buffer of the aborted connection (a few hundred per intake) are lost, and a few can arrive twice. The RELP output has no such option.
- `protocol` is case-insensitive. An empty `intakes.yaml` counts as no intakes, as `{}` already did, and a missing one is reported in an `ERROR:` line: both ended in a traceback.
- An empty `DISK_SPACE` (`DISK_SPACE=` in the compose file) now means the default 32g: it rendered an empty `queue.maxDiskSpace`.
- Customers who add rsyslog configuration through `/extended_conf` or build their own image `FROM` this one should check it on 3.0.0. To stay on the previous base, pin `ghcr.io/sekoia-io/sekoiaio-docker-concentrator:2.7.13` instead of `latest`.

## [2.7.13]

- Print at startup the Forwarder version, the rsyslog version, the versions of the rsyslog, RELP and TLS packages, the open-file limit (soft and hard), the region and the endpoint. The version comes from the new `VERSION` file, which the release workflow also reads for the image tag, so the tag and the version the container reports cannot drift apart.
- Give the RELP output an explicit CA bundle (`tls.cacert`, the system bundle): librelp 1.14 and later no longer fall back on the system CA store, and refuse every RELP connection without it.

## [2.7.12]

- Fix events lost during an intake outage on RELP outputs since 2.7.11. Up to 8 queue workers each held a batch of up to 1024 messages while waiting for the intake, so the queue was full before rsyslog started spooling to disk, and every new message from a UDP source was dropped (a TCP source was held back instead). The batch size of RELP queues now scales with the queue size and the number of sessions, so the queue spills to disk again.

## [2.7.11]

- Raise the RELP window from 128 to 1024 unacknowledged messages, so RELP output is no longer capped at a few hundred messages per second on high-latency links (about 520 msg/s at 210 ms round trip before, about 4,100 after). `relp_window_size` on an intake overrides it.
- Let RELP intakes open up to 8 sessions in parallel while their queue holds a backlog, so a burst is drained several times faster; idle intakes keep one session. `relp_sessions` on an intake changes the maximum.
- Enable TCP keepalive on TCP and TLS inputs, so sessions left open by a sender that crashed or lost its network are closed after about 90 seconds instead of holding a file descriptor forever.
- Raise the open-file limit to 65536 in the compose example (`ulimits.nofile`): Docker's default of 1024 is reached by a few dozen intakes.
- Stop the container with an error when an intake key is invalid, instead of starting rsyslog without any output and restarting in a loop.

## [2.7.10]

- Enforce `DISK_SPACE` on every intake queue and on the forwarder monitoring queue (`queue.maxDiskSpace`):
  - Fixes per-intake queues growing on disk without any limit until the host disk is full
  - Each queue is capped at the full `DISK_SPACE` value, not a share of it, so a busy intake can still use all of it

## [2.7.9]

- Allow each intake to select RELP over TLS independently of the Forwarder's default output.

## [2.7.8]

- Update to Ubuntu 26.04 to pick up the rsyslog fix for outbound GnuTLS handshakes that can stall forwarding indefinitely.

## [2.7.6]

- Support SGP1 region

## [2.7.5]

- Add `action.resumeRetryCount=-1` and `action.resumeInterval=30` to all output actions:
  - Fixes issue where rsyslog would suspend forwarding actions after network outages
  - Ensures queued logs are reliably resent when connectivity is restored
  - Prevents data loss during temporary network interruptions
  - Applies to TCP, RELP, and stats monitoring output actions in all templates (template.j2, template_tls.j2, stats_template.j2)

## [2.7.4]

- Update default regional intake endpoint

## [2.7.3]

- Customize destination endpoint

## [2.7.2]

- Reset counters for forwarder monitoring events
- Added the ability to define a custom queue size for an intake.
- Introduced the capability to send events to Sekoia using the RELP protocol.

## [2.7.1]

- Support USA1 region
- Fix TLS template

## [2.7.0]

- Enable forwarder monitoring

## [2.6.0]

- Add the support of TLS

## [2.5.1]

- Check the format of Intake keys.

## [2.5]

- Added the support of multi-region

## [2.4]

- Capacity to import a custom rsyslog configuration

## [2.3]

- Improve performances for multiple ruleset configuration (ref: https://www.rsyslog.com/doc/concepts/multi_ruleset.html#rulesets-and-queues)

## [2.2]

- Update main queue settings

## [2.1]

- Add local timestamp in rsyslog header instead of received timestamp 

## [2.0]

- Manage syslog RFC 3164 (only 5424 in 1.0 version)
- Add advanced debug options
- Update implementation from bash to jinja

## [1.0] 

- Initial version