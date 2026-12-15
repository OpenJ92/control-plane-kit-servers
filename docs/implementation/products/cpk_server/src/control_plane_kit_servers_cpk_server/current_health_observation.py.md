Source: [current_health_observation.py](../../../../../../products/cpk_server/src/control_plane_kit_servers_cpk_server/current_health_observation.py).
Maintain with the selected Operations proposal and protected transport.

The standard MCP command and HTTP request enter the same Operations service.
Operations binds the caller and idempotency key to one observation, selects the
receiver on Current, and authorizes each key use and the subsequent send.

The dispatcher checks that the gateway, runtime, ingress socket and receiver
agree. It derives the gateway's target ID from the installed route declaration.
The signer obtains separate transit and workload credentials. The transport
returns the verified receiver result or a bounded failure. A lost reply can
leave an uncertain outcome. Reading a receipt uses the store alone.

The [client tests](../../../../../../products/cpk_server/current_postgres_tests/test_current_health_observation_clients.py)
exercise the MCP and HTTP boundary with PostgreSQL and an in-process gateway
and receiver. Installed HTTPS and gateway reachability require a deployed check.
