# Sekoia.io Forwarder

The files in this repository are used to build and create a Docker container running a Rsyslog as a concentrator to forward events to Sekoia.io.

To catch incoming events and apply the right intake key, this image processes each source on a specific TCP port.

The build is based on the official rsyslog image (`rsyslog/rsyslog-minimal`, Ubuntu 24.04 with the rsyslog project's packages) and will install all the required components. Version 3.0.0 moved to this base; pin `2.7.13` to stay on the previous one.

## Migrating from 2.x to 3.0

Version 3.0 builds the Forwarder on the official rsyslog image, with the latest rsyslog and RELP releases, and checks its configuration at startup: a configuration that 2.x accepted can now stop the container. Check the following points before you set the image tag to `3.0.0`.

| If your 2.x setup… | With 3.0 |
| --- | --- |
| Downloads `docker-compose.yml` or `intakes.yaml` from the `docker-compose/` folder of this repository | Download them from `deploy/`. |
| Starts without mounting an `intakes.yaml` | The image no longer ships one: mount yours at `/intakes.yaml`. |
| Mounts a file at `/SEKOIA-IO-intake.pem` | It is no longer read. Mount a CA bundle over `/etc/ssl/certs/ca-certificates.crt`, see [Trusted certificate authorities](#trusted-certificate-authorities). It replaces the bundle of the image: it must also hold the public root certificates. |
| Has in `intakes.yaml` a field that is misspelled or not in [docs/configuration.md](docs/configuration.md), an invalid value, a quoted boolean (`debug: "True"`), an intake without `protocol` or `port`, a `stats` entry with other fields than `name`, `intake_key`, `queue_size` and `stats`, or two intakes with the same name or port | The container stops with one `ERROR:` line per problem. Fix each one. |
| Sets `REGION` to an unknown value, or `REGION=OTHER` without `ENDPOINT` | The container stops: 2.x sent to FRA1 instead. |
| Sets `RELP_OUTPUT` to anything else than `true`, `false`, `1`, `0`, `yes`, `no`, `on` or `off` | Use `true` to send with RELP. `RELP_OUTPUT=false` now means syslog. |
| Sets `DISK_SPACE` with another unit than `k`, `m`, `g`, `t`, `p` or `e` (such as `180GB`) | Use `180g`. |
| Adds rsyslog configuration in `/extended_conf`, or builds its own image `FROM` this one | Test it on 3.0 first: rsyslog is a newer version, and the image no longer contains `wget`. |

To check your configuration without starting the Forwarder, run this from the folder of your `docker-compose.yml`, with the image tag set to `3.0.0`. It prints the startup log or the errors, then lets rsyslog check the configuration, including `/extended_conf`, and exits:

```bash
sudo docker compose run --rm rsyslog rsyslogd -N1
```

You can upgrade with messages waiting in the disk queues: 3.0 sends the messages that 2.x saved in `./disk_queue`.

Going back is different: 3.0 saves its queues in a format that 2.x does not read (`sekoia_*_queue.segq` folders instead of `.qi` files). 2.x starts, ignores them and does not send those messages. To go back:

1. Stop the log sources from sending to the Forwarder, and wait until the intake has received their events.
2. Stop the container: `sudo docker compose stop`. rsyslog saves to `./disk_queue` the messages it still holds in memory.
3. Check that `./disk_queue` holds no `sekoia_*` file or folder. If it does, start 3.0 again (`sudo docker compose start`) to send them, and go back to step 2.
4. If you mounted a CA bundle over `/etc/ssl/certs/ca-certificates.crt`, also mount it at `/SEKOIA-IO-intake.pem`: 2.x reads the certificate authorities of its syslog output from that file. Keep both mounts.
5. Set the tag to `2.7.13` and recreate the container: `sudo docker compose up -d`.

The full list of changes is in the [CHANGELOG](CHANGELOG.md#300).

## Prerequisites

To be able to run the container you need:

* A `x86-64` Linux host using one of these templates:
  | Number of assets |  vCPUs |  RAM (Go) | Disk size (Go) | Sekoia concentrator settings                   |
  |------------------|:------:|:---------:|:--------------:|:----------------------------------------------:|
  | `1000`           |   `2`  |   `4`     |     `200`      |  `MEMORY_MESSAGES=2000000 / DISK_SPACE=180g`   |
  | `10 000`         |   `4`  |   `8`     |     `1000`     |  `MEMORY_MESSAGES=5000000 / DISK_SPACE=980g`   |
  | `50 000`         |   `6`  |   `16`    |     `5000`     |  `MEMORY_MESSAGES=12000000 / DISK_SPACE=4980g` |

> [!NOTE]
> These data are recommendations based on standards and observed averages on Sekoia.io, so they may change depending on use cases.

* Last version of Docker Engine. You will find all the installation process on the [official website](https://docs.docker.com/engine/install/)
* INBOUND TCP or UDP flows opened between the systems/applications and the concentrator on the ports of your choice
* OUTBOUND TCP flow opened towards:
  * **`FRA1`** intake.sekoia.io on port 10514 
  * **`FRA2`** intake.fra2.sekoia.io on port 10514 
  * **`MCO1`** intake.mco1.sekoia.io on port 10514 
  * **`UAE1`** intake.uae1.sekoia.io on port 10514 
  * **`USA1`** intake.usa1.sekoia.io on port 10514 
  * **`SGP1`** intake.sgp1.sekoia.io on port 10514 
  

## Deploy folder
The `deploy` folder contains the two files needed to start the container with docker compose: `docker-compose.yml` and `intakes.yaml`. Copy them and adapt them to your setup. In versions 2.x, this folder was called `docker-compose`.

### intakes.yaml file
The `intakes.yaml` file is used to tell Rsyslog what ports and intake keys to use. [docs/configuration.md](docs/configuration.md) lists every field and environment variable. The Forwarder checks them at startup: an unknown field or an invalid value stops the container with an `ERROR:` line that names it.
In the `intakes` key, specify:
* a name (it has nothing to do with Sekoia.io, it can be a random value)
* the protocol, tcp, udp or tls
* a port, to process incoming events
* the intake key

**Example**:
```yaml
---
intakes:
- name: Techno1
  protocol: tcp
  port: 20516
  intake_key: INTAKE_KEY_FOR_TECHNO_1
- name: Techno2
  protocol: tcp
  port: 20517
  intake_key: INTAKE_KEY_FOR_TECHNO_2
- name: Techno3
  protocol: tcp
  port: 20518
  intake_key: INTAKE_KEY_FOR_TECHNO_3
```

#### Select the output protocol per intake

Set `relp_output: true` on an intake to forward its events using RELP over TLS on port 11514. Set `relp_output: false` to use syslog over TCP/TLS on port 10514, even when `RELP_OUTPUT` is enabled for the container. Intakes without this field follow the container's `RELP_OUTPUT` setting.

RELP waits for the acknowledgment of its oldest messages once 1024 are in flight, so its throughput is at most about 1024 messages per round trip to Sekoia (about 4,000 messages per second at 200 ms). For a very busy intake on a high-latency link, raise it with `relp_window_size` on the intake.

During a burst, a RELP intake opens up to 8 sessions in parallel to drain its queue, and goes back to one session about a minute after the queue is empty. Set `relp_sessions` on the intake to change this maximum. Messages sent in parallel sessions may reach Sekoia out of order.

Add the field to the existing intake in `intakes.yaml`:

```yaml
- name: SonicWall
  protocol: tcp
  port: 20516
  intake_key: INTAKE_KEY_FOR_SONICWALL
  relp_output: true
```

The `protocol` field still controls how the Forwarder receives events from the source. Forwarder monitoring entries keep their TCP/TLS output. Check that the selected destination port is reachable from the host, then restart the Forwarder with the existing spool mounted to apply the change.

#### Debug 
A debug variable is available in order to debug a specific intake, for example 

```yaml
---
intakes:
- name: Techno1
  protocol: tcp
  port: 20516
  intake_key: INTAKE_KEY_FOR_TECHNO_1
- name: Techno2
  protocol: tcp
  port: 20517
  intake_key: INTAKE_KEY_FOR_TECHNO_2
  debug: True
- name: Techno3
  protocol: tcp
  port: 20518
  intake_key: INTAKE_KEY_FOR_TECHNO_3
```

When debug is set to true, the raw event received and the output message will be printed in STDOUT. Each one will be respectively identified using tags: : [Input $INTAKE_KEY] & [Output $INTAKE_KEY]

### Docker-compose file
To ease the deployment, a `docker-compose.yml` file is suggested and a template is given.

#### Environment variables
This image uses two environment variables to customize the container. These variables are used to define a queue for incoming logs in case there is an temporaly issue in transmitting events to Sekoia.io. The queue stores messages in memory up to a certain number of events and then store them on disk.

```yaml
environment:
    - MEMORY_MESSAGES=2000000
    - DISK_SPACE=180g
    - REGION=FRA1
```
* `MEMORY_MESSAGES=2000000` means queues are allowed to store up to 2,000,000 messages in memory. If we consider a message size is 1.2KB, then you will use 2,4GB of RAM memory (2000000 * 1.2KB = 2.4GB). Note that this value is distributed among the configured intakes. For example, if 10 intakes are configured, each queue will have a retention capacity of 200,000 messages.
* `DISK_SPACE=180g` means each intake queue is allowed to store up to 180 gigabytes of messages on disk. Unlike `MEMORY_MESSAGES`, this value is not divided among intakes: it applies to **each** configured intake, so the total disk usage can reach the number of intakes multiplied by `DISK_SPACE`. Make sure the disk holding `/var/spool/rsyslog` is sized accordingly.
* `REGION=FRA1` is the region where to send the logs. Currently many options are available: `FRA1`, `FRA2`, `MCO1`, `USA1`, `UAE1`, `SGP1` or `OTHER` combined with the `ENDPOINT` variable to define a custom destination

[Here](#prerequisites) you will find recommendations to set these variables based on the number of assets. You can also define your own values, which should be chosen according to your virtual machine's template.

> **Info**: 
>  In case you want to set a specific retention size in memory for a particular intake, you can define it using this type of configuration:
>  ```yaml
>  - name: Techno1
>    protocol: tcp
>    port: 20516
>    intake_key: INTAKE_KEY_FOR_TECHNO_1
>    queue_size: 100000
>  ```
>  Note that other intakes will retain their default values, which is MEMORY_MESSAGES divided by the total number of intakes.

#### Hostname
The forwarder monitoring events are generated by Rsyslog itself, so they are sent with the hostname of the container. By default, Docker sets it to a random container ID. To identify the machine running the forwarder in these events (`log.hostname`), set the container hostname to the name of the machine:
```yaml
hostname: sekoia-forwarder
```

Logs relayed from your assets are not affected: they keep their own hostname.

#### Ports
Ports in Docker are used to perform port forwarding between the host running the container and the container itself.
```yaml
ports:
    - "20516-20518:20516-20518"
```

`20516-20518:20516-20518` means that every packets coming through the TCP port `20516`, `20517` or `20518` to the host will be forwarded to the Rsyslog container on the port `20516`, `20517` or `20518`. Please adapt these values according to the `intakes.yaml` file.

#### Volumes

Volumes are used to share files and folders between the host and the container.

```yaml
volumes:
    - ./intakes.yaml:/intakes.yaml
    - ./disk_queue:/var/spool/rsyslog
```

* `./intakes.yaml:/intakes.yaml` is used to tell Rsyslog what ports and intake keys to use.
* `./disk_queue:/var/spool/rsyslog` is used when the rsyslog queue stores data on disk. The mapping avoids data loss if logs are stored on disk and the container is deleted.

#### Trusted certificate authorities

The Forwarder checks the certificate of the Sekoia.io intake against the certificate authorities of the system (`/etc/ssl/certs/ca-certificates.crt`), which each image build updates. To trust other authorities, for example behind a proxy that inspects TLS, mount your own bundle over that file. It replaces the system one, so include the public roots too:

```yaml
volumes:
    - ./my-ca-bundle.pem:/etc/ssl/certs/ca-certificates.crt:ro
```

#### Import a custom rsyslog configuration 

You can add your own additional rsyslog configuration. It can be useful to deal with specific use cases which are not supported natively by the Sekoia.io concentrator. To enable it, you simply have to create a new folder called `extended_conf` and put an additional your rsyslog file into (your file must have the extension *.conf). You do not have to deal with the `intake.yaml` file. Your custom configuration will be added in addition to the intake definition and will not erase exisiting ones. 

You can define your own method for obtaining logs using rsyslog modules, but you still need to forward events to Sekoia.io by providing a syslog-valid message with your intake key as a header, as follows:

```bash
input(type="imtcp" port="20521" ruleset="remote20521")
template(name="SEKOIAIO_Template" type="string" string="<%pri%>1 %timegenerated:::date-rfc3339% %hostname% MY-APP-NAME - LOG [SEKOIA@53288 intake_key=\"MY-INTAKE-KEY\"] %msg%\n")
ruleset(name="remote20521"){
action(
    name="action"
    type="omfwd"
    protocol="tcp"
    target="intake.sekoia.io"
    port="10514"
    TCP_Framing="octet-counted"
    StreamDriver="gtls"
    StreamDriverMode="1"
    StreamDriverAuthMode="x509/name"
    StreamDriverPermittedPeers="intake.sekoia.io"
    Template="SEKOIAIO_Template"
    )
}
```

Once additional configuration has been added, you simply have to mount them in the docker as following: 

```yaml
volumes:
    - ./intakes.yaml:/intakes.yaml
    - ./extended_conf:/extended_conf
    - ./disk_queue:/var/spool/rsyslog
```

#### Additional options

```yaml
ulimits:
  nofile:
    soft: 65536
    hard: 65536
restart: always
pull_policy: always
```

* `ulimits.nofile`: the maximum number of files and connections the concentrator can keep open. Docker's default soft limit is 1024, and each intake uses several of them (listener, sender sessions, outbound connection, queue files). Once the limit is reached, the concentrator can no longer reconnect to Sekoia and stops forwarding until it is restarted.

* `restart: always`: this line indicates to restart the concentrator everytime it stops. That means if it crashes, if you restart Docker or if you restart the host, the concentrator will start automatically.
* `pull_policy: always`: docker compose will always try to pull the image from the registry and check if a new version is available for the tag specified.

## Configure TLS for an Intake

Sending logs between the forwarder and Sekoia is always encrypted with TLS. However, by default, if you use the `tcp` or `udp` protocol option in your intake configuration, the logs between your devices and the forwarder will not be encrypted. This section shows you how to configure TLS between a source and the forwarder.

### Configuration of the docker-compose.yml

Activating TLS requires setting up an encryption key, a certificate, and a CA certificate. These should be placed in the `./certs` directory within the forwarder's directory.
Therefore it is necessary to mount this volume. Add the following line to the configuration:

```yaml
volumes:
    - ./certs:/certs
    [...]
```

### Creating the Key and Certificate

We will now create the key and certificate that will be used for encryption. In this case, we will create a self-signed certificate, meaning that the server certificate and the CA (Certificate Authority) certificate will be the same. If you have expertise in managing certificates, you can create a certificate signed by a real CA.

1. Create the directory and navigate to it:

```sh
mkdir certs && cd certs
```

2. Install OpenSSL

#### Debian + Ubuntu

```bash
sudo apt update
sudo apt install -y openssl
```

#### Fedora + Red Hat + CentOS (yum)

```bash
sudo yum update
sudo yum install -y openssl
```

#### Fedora + Red Hat + CentOS (dnf)
    
```bash
sudo dnf update
sudo dnf install -y openssl
```

3. Create the key and certificate

```sh
openssl req -x509 \
            -sha256 -days 1825 \
            -nodes \
            -newkey rsa:4096 \
            -keyout server.key -out server.crt
```

- `openssl req`: Launches the process to create a Certificate Signing Request (CSR) or a self-signed certificate.
- `-x509`: This option tells OpenSSL to generate a self-signed certificate rather than a CSR.
- `-sha256`: Specifies that the SHA-256 hashing algorithm should be used for the certificate's signature.
- `-days 1825`: Sets the certificate's validity period to 1825 days, which corresponds 5 years.
- `-nodes`: This stands for "no DES" and indicates that the private key should not be encrypted, meaning no password will be required to use the private key.
- `-newkey rsa:4096`: Generates a new RSA key pair of 4096 bits in length, and simultaneously creates a certificate request using this key pair.
- `-keyout server.key`: Specifies the file where the generated private key should be saved. In this case, it will be saved to `server.key`.
- `-out server.crt`: Specifies the file where the generated self-signed certificate should be saved. In this case, it will be saved to `server.crt`.

4. Change permissions on the files

```sh
chmod 600 server.key server.crt
```

## Usage
To start (and create if needed) the container:
```bash
sudo docker compose up -d
```

To start (and create if needed) the container in interactive mode:
```bash
sudo docker compose up
```

At startup, the container log shows the Forwarder version, the rsyslog, RELP and TLS package versions, the open-file limit (soft and hard), the region, the endpoint, and the queue size and disk space of each intake. Include it when you contact the support:
```bash
sudo docker compose logs | head -n 40
```

To view container logs when using the Debug variable:
```bash
sudo docker compose logs
```

To view container logs for a specific intake when using the Debug variable:
```bash
sudo docker compose logs | grep "YOUR_INTAKE_KEY"
```

To stop the container:
```bash
sudo docker compose stop
```

To delete the container (container needs to be stopped):
```bash
sudo docker compose rm
```

## OPTIONAL: Build the image
If you don't want to use the image available at `ghcr.io/sekoia-io/sekoiaio-docker-concentrator` - **EXPERT MODE** -, you can also build the image on your own.

To build the image:
```bash
docker build -f image/Dockerfile -t sekoiaio-docker-concentrator:latest .
```

> [!IMPORTANT]
> Be sure to adapt the `docker-compose.yml` accordingly and change `image: ghcr.io/sekoia-io/sekoiaio-docker-concentrator:x` by `image: sekoiaio-docker-concentrator:latest` if you use this method

## Tests

The tests run the image in Docker next to a fake Sekoia intake and syslog senders. They need Docker, OpenSSL and [uv](https://docs.astral.sh/uv/):

```bash
docker build -f image/Dockerfile -t sekoiaio-docker-concentrator:test .
uv run pytest tests/integration
```

They run in parallel, one test file per worker (pytest-xdist, `addopts` in `pyproject.toml`). Add `-n 0` to run them one at a time, for example with `-s` or `--pdb`.

The unit tests run the configuration generator on the host, with its files in a temporary directory. They must cover all of its code:

```bash
uv run pytest tests/unit --cov -n 0
```

The options are defined in [forwarder.yaml](forwarder.yaml), which generates `image/sekoia_concentrator/spec.py` and `docs/configuration.md`. After a change, regenerate them; the unit tests fail while they are stale:

```bash
uv run python scripts/generate_spec.py
```

The code is checked with ruff, mypy and ty, as in CI:

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run ty check
```

Set `CONCENTRATOR_IMAGE` to test another image, for example a published version. The tests also run on every pull request.
