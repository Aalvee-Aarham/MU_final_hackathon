"""Model Context Protocol adapter (roadmap #6): external read tools for the triage agent.

`client` speaks JSON-RPC 2.0 over stdio or streamable HTTP; `toolbox` applies the policy allowlist, vetoes tools a
server marks destructive and checks arguments against the server's schema; `demo_server` is a local stdio server that
stands in for a Grafana / Kubernetes MCP server in the demo. What a server returns is untrusted text: the core wraps it
(application/investigate.py), this adapter only moves bytes."""
