Source: [test_management_edge_clients.py](../../../../../products/cpk_server/current_postgres_tests/test_management_edge_clients.py).
Maintain this companion with the MCP client and draft contracts.

Both MCP modes inspect the graph schema. With the merged management-edge
Core, a writer creates a draft and adds a receiver in revision 2. A fresh
client reads the saved edge set. One mode loses the completed response and
requires exactly one submission. A stale revision or revoked grant must
leave stored state intact. Legacy Core rejects undeclared edge input.

The packaged check uses the selected Operations revision’s test data and
disposable PostgreSQL. It leaves Current and Desired unchanged. Gateway
delivery and actual Docker replacement require separate evidence.
