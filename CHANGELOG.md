# Changelog

All notable changes with sekoiaio concentrator will be documented in this file.

## [2.7.16]

- Fix forwarding from TCP and TLS sources stopping for as long as the intake does not take the messages of one connection. rsyslog slows TCP sources down to one message per second once a queue is 70% full (`queue.lightDelayMark`), but only starts storing on disk at 90%: with a TCP source the queue stayed at 70%, never reached the disk, and nothing was forwarded until the intake read again or the container was restarted, without any error in the logs. The intake queues no longer slow their sources down at 70% (`queue.lightDelayMark="0"`): they fill up, spill to disk, and the disk part is forwarded over a new connection. Once the queue and its `DISK_SPACE` are both full, a TCP source is slowed down and loses messages: rsyslog waits 2 seconds for room (`queue.timeoutEnqueue`), then drops the message without logging it. Before, a TCP source was held back at 70% and lost nothing.
- **Check your disk size before upgrading if you have TCP or TLS intakes**: during an outage each of them can now fill its whole `DISK_SPACE`, which it rarely touched before. With 3 intakes and `DISK_SPACE=180g`, that is up to 540 GB in `/var/spool/rsyslog`.

## [2.7.15]

- Fix the RELP output outside FRA1: it targeted `relp.intake.<region>.sekoia.io`, a name that does not exist, so nothing was sent. Every region serves RELP on its intake host, port 11514: the RELP output now targets `intake.fra2.sekoia.io`, `intake.mco1.sekoia.io`, `intake.uae1.sekoia.io`, `intake.usa1.sekoia.io` or `intake.sgp1.sekoia.io`, and still `relp.intake.sekoia.io` in FRA1, whose certificate is for that name. With `REGION=OTHER`, it targets `ENDPOINT` as is (except `intake.sekoia.io`, which still means `relp.intake.sekoia.io`): an endpoint starting with `intake` no longer gets a `relp.` prefix.

## [2.7.14]

- Fix `RELP_OUTPUT=false` turning RELP on: any non-empty value did, including `false`, `0` and `no`. Outside FRA1, where the RELP output targets `relp.intake.<region>.sekoia.io`, a name that does not exist, nothing was sent. The environment variables are now read with pydantic-settings: `RELP_OUTPUT` takes a boolean, such as `true`, `false`, `1`, `0`, `yes`, `no`, `on` or `off`, in any case. An empty variable counts as unset, for every variable: `RELP_OUTPUT=` means `false`, and `MEMORY_MESSAGES=` means 100000 instead of ending in a traceback. `relp_output` in `intakes.yaml` still overrides it for its intake.
- **Check your egress firewall if you set `RELP_OUTPUT=false` (or `0`, `no`, `off`) in FRA1**: events were sent over RELP to `relp.intake.sekoia.io:11514`, and now go over syslog TLS to `intake.sekoia.io:10514`. To stay on RELP, set `RELP_OUTPUT=true`.
- A `RELP_OUTPUT` that is not a boolean (such as `enabled`) still turns RELP on, and now prints a `WARNING: environment variable …` line. Version 3.0 will refuse it: use `true` or `false`.
- An invalid `MEMORY_MESSAGES` now stops the container with an `ERROR: environment variable …` line: a value that is not a whole number ended in a traceback, and one below 1 was accepted.
- An empty `DISK_SPACE` (`DISK_SPACE=` in the compose file) now means the default 32g: it rendered an empty `queue.maxDiskSpace`.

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