"""What both ends of the agent wire say, written once: the bridge (``annzarro/agent/bridge``), the CLI side (``annzarro/agent``)
and the server (``annzarro/server/agent``) import these names, so a word changed here changes on both sides together.

Stdlib only, and no import from ``annzarro.server`` or ``annzarro.agent.bridge``, so either side can import it. The tests keep
their own literals on purpose (``annzarro/tests/agent/test_wire_shared.py`` scans that no module of the two sides types one again)."""

# ---- routes ---------------------------------------------------------------------------------------------------------------
API = "/api/v1/agent"
MCP_PATH = "/mcp"
HELLO_PATH = API + "/hello"
#: the text anybody may read, and how it begins to say that agents are off
TEXT_PATH = "/agent"
AGENTS_OFF = "Agents are off on this AnnZarro"
PAIR_PATH = API + "/pair"
LOCAL_HELLO_PATH = API + "/local/hello"
LOCAL_UNLOCK_PATH = API + "/local/unlock"
LOCAL_CONNECT_PATH = API + "/local/connect"
COLLECT_PATH = API + "/collect"
GUIDE_PATH = API + "/guide"

#: the versions of MCP that are spoken, the newest first
MCP_PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")

# ---- headers ----------------------------------------------------------------------------------------------------------------
INSTANCE_HEADER = "X-AnnZarro-Instance"
OWNER_HEADER = "X-AnnZarro-Owner"
VISITOR_HEADER = "X-AnnZarro-Visitor"
#: the signature of a request or an answer on the page's port; the headers it covers are named in ``messages.SIGNED``
SIGNATURE_HEADER = "X-AnnZarro-Signature"

# ---- the program -------------------------------------------------------------------------------------------------------------
#: the first version that connects an agent, and what an agent without the program writes in place of ``annzarro`` where uv is installed. The
#: quotes belong to it: without them a shell reads ``>`` as "write into a file". ``--no-build``: only packages that are ready to use, since an older
#: Linux would compile the newest h5py and fail
PROGRAM_FROM = "0.10"
PROGRAM_BY_UVX = f'uvx --no-build "annzarro>={PROGRAM_FROM}"'

# ---- ids ----------------------------------------------------------------------------------------------------------------------
#: an instance id or a handshake nonce: 128 bits, 32 lowercase hex characters
HEX32_PATTERN = r"^[0-9a-f]{32}$"
#: a run file's secret: 256 bits, 64 lowercase hex characters
HEX64_PATTERN = r"^[0-9a-f]{64}$"

# ---- the owner handshake (run file proof) -------------------------------------------------------------------------------------
#: the fields of a handshake MAC are joined by one NUL
FIELD_SEP = "\0"
LABEL_SERVER = "server"
LABEL_CLIENT = "client"
PURPOSE_UNLOCK = "unlock"
PURPOSE_CONNECT = "connect"

# ---- the pairing code ---------------------------------------------------------------------------------------------------------
#: no I and O (and no 0 and 1): 32 characters
PAIRING_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
PAIRING_LENGTH = 16
#: how long a code lives
PAIRING_TTL_S = 600

# ---- the fingerprint of a key (annzarro/agent/fingerprint.py makes and reads it) ------------------------------------------------
#: whose key it is and, as the digit, the version that defines the hash and the cut
SERVER_KEY_PREFIX = "AZS1"
AGENT_KEY_PREFIX = "AZA1"
#: the connect string: AnnZarro's fingerprint, an invitation (``PAIRING_LENGTH`` characters) and the port for agents in one text
CONNECT_PREFIX = "AZC1"
#: characters of ``PAIRING_ALPHABET`` that hold the hash, 5 bits each: 200 bits. Two check characters follow them
FINGERPRINT_LENGTH = 40

# ---- pairing by request code (contract 0.10.0, section 6) -------------------------------------------------------------------------
#: the listener a request came to, as the agent signs it
WAY_ENTRANCE = "entrance"
WAY_PAGE = "page"
