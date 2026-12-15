# Changelog

All notable changes with sekoiaio concentrator will be documented in this file.

## [Unreleased]

- Rebuild librelp with a fix for the RELP output stall: the client TLS handshake is now bounded by the connect timeout, so a server that accepts the TCP connection and never answers no longer blocks the output forever (rsyslog/librelp#400). The patched package is rebuilt from the rsyslog project's latest librelp at each build.
- **Breaking:** the image is built on the official rsyslog image (`rsyslog/rsyslog-minimal`, Ubuntu 24.04 with the rsyslog project's packages) instead of `ubuntu:26.04`. Each build upgrades rsyslog and librelp to the latest release of the project (rsyslog 8.2612.1 and librelp 2.0.0 today, instead of 8.2512.0 and 1.12.0).
- Give the RELP output an explicit CA bundle (`tls.cacert`, the system bundle): librelp 1.14 and later no longer fall back on the system CA store, and refuse every RELP connection without it.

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