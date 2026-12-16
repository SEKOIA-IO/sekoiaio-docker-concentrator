# Configuration reference

<!-- generated from forwarder.yaml by scripts/generate_spec.py: do not edit -->

The Forwarder checks its configuration at startup. An unknown option or an invalid value stops the container
with an `ERROR:` line that names it.

## Environment variables

| Variable | Type | Default | Description |
| --- | --- | --- | --- |
| `REGION` | region | `FRA1` | Region of your Sekoia.io community, case-insensitive. `OTHER` sends the events to `ENDPOINT`. |
| `ENDPOINT` | string matching `^[A-Za-z0-9.-]+$` |  | Host to send the events to. Required when `REGION` is `OTHER`, ignored otherwise. |
| `MEMORY_MESSAGES` | integer, at least 1 | `100000` | Messages kept in memory, shared between the intakes that have no `queue_size`. |
| `DISK_SPACE` | string matching `^[0-9]+[kKmMgGtTpPeE]?$` | `32g` | Disk space each intake queue can use once its memory part is full, with an optional rsyslog size suffix: `k`, `m`, `g`, `t`, `p`, `e` (powers of 1000) or `K`, `M`, `G`, `T`, `P`, `E` (powers of 1024). |
| `RELP_OUTPUT` | boolean | `false` | Send the events of the intakes without `relp_output` with RELP over TLS (port 11514) instead of syslog over TLS (port 10514). Accepts `true`, `false`, `1`, `0`, `yes`, `no`, `on`, `off`. |

## Regions

| `REGION` | Endpoint |
| --- | --- |
| `FRA1` | `intake.sekoia.io` |
| `FRA2` | `intake.fra2.sekoia.io` |
| `MCO1` | `intake.mco1.sekoia.io` |
| `UAE1` | `intake.uae1.sekoia.io` |
| `USA1` | `intake.usa1.sekoia.io` |
| `SGP1` | `intake.sgp1.sekoia.io` |
| `OTHER` | `ENDPOINT` |

## Intakes

`intakes.yaml` lists the intakes under `intakes`. An entry with `stats: true` sends the Forwarder's health
metrics: it takes only the fields marked in the *Stats* column.

| Field | Type | Default | Stats | Description |
| --- | --- | --- | --- | --- |
| `name` | string matching `^[^/"\\]+$` | required | yes | Name of the intake. Lowercased with spaces replaced by `_`, it names the rsyslog queue and files: it must be unique, and cannot contain `/`, `"` or `\`. |
| `intake_key` | string matching `^[a-zA-Z0-9]{16}` | required | yes | Intake key of the intake in Sekoia.io. |
| `protocol` | `tcp`, `udp` or `tls` |  |  | How the sources send their events to the Forwarder: `tcp`, `udp` or `tls`, case-insensitive. Required except with `stats`. `tls` needs a certificate in `/certs`. |
| `port` | integer, 1 to 65535 |  |  | Port the Forwarder listens on for this intake. Required except with `stats`. Unique per transport: `tcp` and `tls` intakes share the TCP ports. |
| `tls_key_name` | string matching `^[A-Za-z0-9._-]+$` | `server` |  | With `protocol` `tls`, the private key of the Forwarder is `/certs/<tls_key_name>.key`. |
| `tls_cert_name` | string matching `^[A-Za-z0-9._-]+$` | `server` |  | With `protocol` `tls`, the certificate of the Forwarder is `/certs/<tls_cert_name>.crt`. |
| `tls_ca_name` | string matching `^[A-Za-z0-9._-]+$` | `server` |  | With `protocol` `tls`, the CA certificate is `/certs/<tls_ca_name>.crt`. |
| `queue_size` | integer, at least 1 |  | yes | Messages kept in memory for this intake, instead of its share of `MEMORY_MESSAGES`. |
| `debug` | boolean | `false` |  | Print every message the intake receives and sends. |
| `relp_output` | boolean |  |  | Send the events of this intake with RELP over TLS (`true`) or syslog over TLS (`false`). Defaults to `RELP_OUTPUT`. |
| `relp_window_size` | integer, at least 1 | `1024` |  | RELP messages sent before the Forwarder waits for an acknowledgment. Caps the throughput at this many messages per round trip to Sekoia.io. |
| `relp_sessions` | integer, at least 1 | `8` |  | RELP sessions the intake opens in parallel to drain a backlog. Messages sent in parallel sessions can reach Sekoia.io out of order. |
| `stats` | boolean | `false` | yes | Send the Forwarder's health metrics to this intake, of the `Sekoia.io Forwarder Logs` format, instead of receiving events. |
