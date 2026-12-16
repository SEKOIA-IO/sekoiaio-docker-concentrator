"""Fake Sekoia intake: accepts TLS on port 10514 and prints each octet-counted frame on stdout."""

import asyncio
import re
import ssl

FRAME_HEADER = re.compile(rb"(\d+) ")

context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
context.load_cert_chain("/certs/intake.crt", "/certs/intake.key")


async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    print("CONN open", flush=True)
    buffer = b""
    try:
        while data := await reader.read(65536):
            buffer += data
            while (header := FRAME_HEADER.match(buffer)) and len(buffer) >= header.end() + int(header.group(1)):
                end = header.end() + int(header.group(1))
                frame = buffer[header.end() : end].decode(errors="replace").rstrip("\n")
                print(f"FRAME {frame}", flush=True)
                buffer = buffer[end:]
    except (ConnectionError, ssl.SSLError):
        pass
    writer.close()
    print("CONN close", flush=True)


async def main() -> None:
    server = await asyncio.start_server(handle, "0.0.0.0", 10514, ssl=context)
    print("LISTEN", flush=True)
    async with server:
        await server.serve_forever()


asyncio.run(main())
