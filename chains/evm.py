"""EVM-compatible chains (BNB Smart Chain, Ethereum, Base, Polygon, ...) via JSON-RPC."""

import calendar
import re
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from .base import (
    MAX_HISTORY_PAGES,
    Chain,
    HistoryLimitReached,
    HistoryUnavailable,
    Transaction,
    transfer_direction,
)
from .http import post_json
from .settings import get_setting

ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")

# ERC20/BEP20 function selectors
BALANCE_OF = "0x70a08231"
DECIMALS = "0x313ce567"
SYMBOL = "0x95d89b41"

# Chainlink price feed function selector
LATEST_ROUND_DATA = "0xfeaf968c"

MAX_PRICE_AGE_SECONDS = 3600

NATIVE_DECIMALS = 18
HISTORY_PAGE_SIZE = 100


def _hex_to_int(value):
    return int(value, 16) if value not in (None, "", "0x") else 0


def _token_decimals(value):
    """Read decimals sent as hex ('0x12') or as a plain number ('18'). None if missing.

    NodeReal's docs describe this field as hex, but its responses contain plain numbers.
    """
    try:
        return int(str(value), 0)
    except ValueError:
        return None


def _iso_to_unix(text):
    """'2024-05-01T12:34:56.000Z' -> Unix time in seconds."""
    return calendar.timegm(time.strptime(text[:19], "%Y-%m-%dT%H:%M:%S"))


def decode_string(hex_result):
    raw = bytes.fromhex(hex_result[2:])
    if len(raw) == 32:  # some old tokens return bytes32 instead of string
        return raw.rstrip(b"\x00").decode(errors="ignore")
    length = int.from_bytes(raw[32:64], "big")
    return raw[64:64 + length].decode(errors="ignore")


# --- history APIs ---------------------------------------------------------
# EVM nodes can't list an address's transactions, so history comes from an indexer.
# NodeReal and Alchemy offer the same kind of "asset transfers" method, but their
# parameters and responses differ in the details, so each one is converted to a Transfer.


@dataclass
class Transfer:
    """One row from a history API, in the same form whichever API it came from."""

    category: str  # "token", "external" (the transaction's own value) or "internal" (sent by a contract)
    tx_hash: str
    sender: str  # lowercase
    receiver: str  # lowercase; "" if the transaction created a contract
    value: int  # raw amount, before decimals
    asset: Optional[str]  # symbol, if the API knows it
    decimals: Optional[int]  # tokens only; None if the API doesn't know them
    contract: str  # token contract; "" for the native coin
    timestamp: int  # Unix time in seconds
    success: bool
    row_id: str  # the same for one transfer, whichever side (from/to) it was requested from


class TransfersApi:
    """Base class for a history API. Subclasses set the fields below and implement parse."""

    name = ""
    signup_url = ""
    key_name = ""  # the setting that holds the API key
    key_placeholder = None  # a value that means the key hasn't been filled in
    method = ""
    # Each category is requested separately, so a token transfer can be seen before the
    # same transaction's 0-value call. Tokens go first: see Chain.collect_history.
    categories = ()
    extra_params = {}

    def __init__(self, url):
        self.url = url  # the API key is added to the end

    @staticmethod
    def parse(row) -> Transfer:
        raise NotImplementedError


class NodeReal(TransfersApi):
    """nr_getAssetTransfers. Supports BSC and Ethereum."""

    name = "NodeReal"
    signup_url = "https://nodereal.io"
    key_name = "NODEREAL_API_KEY"
    key_placeholder = "your_nodereal_api_key_here"
    method = "nr_getAssetTransfers"
    categories = ("20", "external", "internal")

    @staticmethod
    def parse(row):
        return Transfer(
            category="token" if row["category"] == "20" else row["category"],
            tx_hash=row["hash"],
            sender=(row.get("from") or "").lower(),
            receiver=(row.get("to") or "").lower(),
            value=_hex_to_int(row.get("value")),
            asset=row.get("asset") or row.get("name"),
            decimals=_token_decimals(row.get("decimal")),
            contract=row.get("contractAddress") or "",
            timestamp=row["blockTimeStamp"],
            success=row.get("receiptsStatus") != 0,
            row_id=f"{row['hash']}:{row['category']}:{row.get('logIndex')}:{row.get('traceIndex')}",
        )


class Alchemy(TransfersApi):
    """alchemy_getAssetTransfers. Supports Base, Ethereum, Polygon, Arbitrum, Optimism and more."""

    name = "Alchemy"
    signup_url = "https://www.alchemy.com"
    key_name = "ALCHEMY_API_KEY"
    method = "alchemy_getAssetTransfers"
    categories = ("erc20", "external", "internal")
    # Without these, Alchemy leaves out timestamps and 0-value transfers (such as contract calls).
    extra_params = {"withMetadata": True, "excludeZeroValue": False}

    @staticmethod
    def parse(row):
        raw = row.get("rawContract") or {}
        return Transfer(
            category="token" if row["category"] == "erc20" else row["category"],
            tx_hash=row["hash"],
            sender=(row.get("from") or "").lower(),
            receiver=(row.get("to") or "").lower(),
            value=_hex_to_int(raw.get("value")),
            asset=row.get("asset"),
            decimals=_token_decimals(raw.get("decimal")),
            contract=raw.get("address") or "",
            timestamp=_iso_to_unix(row["metadata"]["blockTimestamp"]),
            success=True,  # Alchemy's response doesn't say whether a transaction failed
            row_id=row["uniqueId"],
        )


class EvmChain(Chain):
    def __init__(
        self,
        name,
        tokens_file,
        rpc_url,
        native_usd_feed=None,
        native_usd_max_age=MAX_PRICE_AGE_SECONDS,
        history_api=None,
        explorer_tx_url=None,
    ):
        super().__init__(name, tokens_file)
        self.rpc_url = rpc_url
        self.native_usd_feed = native_usd_feed  # Chainlink <native coin> / USD feed contract
        self.native_usd_max_age = native_usd_max_age  # seconds; an older price isn't shown
        self.history_api = history_api  # a TransfersApi, or None if this chain has no history
        self.explorer_tx_url = explorer_tx_url

    def _rpc(self, method, params):
        result = post_json(self.rpc_url, {"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
        if "error" in result:
            raise RuntimeError(result["error"].get("message", result["error"]))
        return result["result"]

    def _call(self, to, data):
        return self._rpc("eth_call", [{"to": to, "data": data}, "latest"])

    def is_valid_address(self, address):
        return bool(address) and bool(ADDRESS_RE.match(address))

    def native_balance_raw(self, address):
        return int(self._rpc("eth_getBalance", [address, "latest"]), 16)

    def token_balance_raw(self, address, contract):
        padded = address[2:].lower().rjust(64, "0")
        return int(self._call(contract, BALANCE_OF + padded), 16)

    def token_info(self, contract):
        decimals = int(self._call(contract, DECIMALS), 16)
        try:
            symbol = decode_string(self._call(contract, SYMBOL))
        except Exception:
            symbol = "TOKEN"
        return symbol, decimals

    def native_price_usd(self):
        if self.native_usd_feed is None:
            return None
        return self.chainlink_price(self.native_usd_feed, self.native_usd_max_age)

    def chainlink_price(self, feed, max_age=MAX_PRICE_AGE_SECONDS):
        """Read the current price from a Chainlink feed contract on this chain."""
        decimals = int(self._call(feed, DECIMALS), 16)
        # latestRoundData() returns (roundId, answer, startedAt, updatedAt, answeredInRound)
        data = bytes.fromhex(self._call(feed, LATEST_ROUND_DATA)[2:])
        answer = int.from_bytes(data[32:64], "big", signed=True)
        updated_at = int.from_bytes(data[96:128], "big")
        if answer <= 0:
            raise RuntimeError("invalid price from feed")
        if time.time() - updated_at > max_age:
            raise RuntimeError("price feed is out of date")
        return Decimal(answer).scaleb(-decimals)

    def tx_url(self, tx_id):
        return f"{self.explorer_tx_url}{tx_id}" if self.explorer_tx_url else tx_id

    def contract_key(self, contract):
        return contract.lower()  # EVM addresses aren't case-sensitive

    def _transfer_rows(self, api_key, category, side, address):
        """Yield transfers newest first where address is the sender or receiver (side).

        Further pages are requested only as they're needed.
        """
        api = self.history_api
        params = {
            "category": [category],
            "order": "desc",
            "maxCount": hex(HISTORY_PAGE_SIZE),
            side: address,
            **api.extra_params,
        }
        for _ in range(MAX_HISTORY_PAGES):
            payload = {"jsonrpc": "2.0", "id": 1, "method": api.method, "params": [params]}
            try:
                response = post_json(api.url + api_key, payload, timeout=30)
            except Exception as e:
                # The key is part of the URL, so make sure it can never appear in an error message.
                raise RuntimeError(str(e).replace(api_key, "<api key>")) from None
            if "error" in response:
                message = str(response["error"].get("message", response["error"]))
                raise RuntimeError(message.replace(api_key, "<api key>"))
            result = response.get("result") or {}
            transfers = result.get("transfers") or []
            yield from transfers
            page_key = result.get("pageKey")
            if not transfers or not page_key:
                return
            params["pageKey"] = page_key
        raise HistoryLimitReached()

    def history(self, address, count):
        api = self.history_api
        if api is None:
            return super().history(address, count)
        api_key = get_setting(api.key_name)
        if not api_key or api_key == api.key_placeholder:
            raise HistoryUnavailable(
                f"transaction history on {self.name} needs a free {api.name} API key ({api.signup_url}). "
                f"Set {api.key_name} in the .env file, or as an environment variable "
                f"(on Vercel: Project Settings > Environment Variables)."
            )
        rules = self.history_token_rules()
        sources = [
            (
                self._to_transaction(api.parse(row), address.lower(), rules)
                for row in self._transfer_rows(api_key, category, side, address)
            )
            for category in api.categories
            for side in ("fromAddress", "toAddress")
        ]
        return self.collect_history(sources, count)

    def _to_transaction(self, transfer, address, rules):
        """Convert a Transfer. address must be lowercase, as the Transfer's addresses are."""
        direction = transfer_direction(address, transfer.sender, transfer.receiver)
        is_token = transfer.category == "token"
        is_zero_value_call = transfer.category == "external" and transfer.value == 0

        hidden = False
        if is_token:
            kind = transfer.asset or "TOKEN"
            decimals = transfer.decimals
            amount = None if decimals is None else Decimal(transfer.value).scaleb(-decimals)
            hidden = self.is_hidden_token(rules, self.contract_key(transfer.contract), amount)
        elif is_zero_value_call and direction != "IN":
            kind, amount = "Contract call", None
        else:
            kind, amount = transfer.asset or "Native coin", Decimal(transfer.value).scaleb(-NATIVE_DECIMALS)

        return Transaction(
            timestamp=transfer.timestamp,
            direction=direction,
            kind=kind,
            tx_id=transfer.tx_hash,
            amount=amount,
            counterparty=transfer.receiver if transfer.sender == address else transfer.sender,
            success=transfer.success,
            hidden=hidden,
            is_token_transfer=is_token,
            # A token transfer also appears as a 0-value call; only the token row is kept.
            is_bare_call=is_zero_value_call,
            # A transfer to yourself comes back from both sides; it's kept once.
            row_id=transfer.row_id,
        )
