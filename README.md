# tx-scanner

A small Python tool that shows wallet balances and transaction history on a blockchain. Supported chains:

- **BNB Smart Chain** (BSC, BEP20 tokens)
- **Ethereum** (ERC20 tokens)
- **Base** (Coinbase's Ethereum layer 2, ERC20 tokens)
- **Tron** (TRC20 tokens)

It shows the native coin (BNB, ETH, TRX) and any tokens you list, such as USDT and USDC. Balances need no API key or extra packages; they're read directly from public nodes. Transaction history on BSC, Ethereum and Base needs a free API key (see Transaction history).

The chain is detected from the address: `0x...` is BSC and `T...` is Tron. BSC, Ethereum and Base addresses look the same, so for Ethereum or Base, add `chain=eth` or `chain=base` (or pick the chain in the web app).

You can use it two ways: a **web app** (below) or the **command line** (`scan.py`, see Usage).

## Web app

The web app does everything the command line does, in a page: enter an address, pick tokens, and switch between **Balances** and **History**. The chain is detected as you type; for a `0x...` address on Ethereum or Base, pick it under **Chain**. Each check is saved in the page's URL, so you can bookmark or share it, e.g. `/?address=TYourAddress&mode=history&view=20`.

### Run it locally

Needs Python 3.8 or newer.

```bash
pip install -r requirements-dev.txt
uvicorn api.index:app --reload
```

Then open http://127.0.0.1:8000. The API reads `NODEREAL_API_KEY` and `ALCHEMY_API_KEY` from `.env`, the same as the command line. Its endpoints are listed at http://127.0.0.1:8000/api/docs.

### Deploy to Vercel

1. Push the repository to GitHub and import it at [vercel.com/new](https://vercel.com/new). Leave the framework preset as **Other**; no build settings are needed.
2. In **Project Settings > Environment Variables**, add `NODEREAL_API_KEY` (for BSC and Ethereum history) and `ALCHEMY_API_KEY` (for Base history). Leave out the ones you don't need.
3. Deploy. [`vercel.json`](vercel.json) sends every request to [`api/index.py`](api/index.py), which serves both the page and the API.

Things to know:
- **Anyone with the link can use it**, and every history check on BSC, Ethereum or Base spends your NodeReal or Alchemy quota (see Transaction history below). Keep the URL private, or turn on [Vercel's deployment protection](https://vercel.com/docs/security/deployment-protection).
- Each request may run for up to 60 seconds (`maxDuration` in `vercel.json`). A history check with many filtered rows can come close to that; if it times out, ask for fewer transactions.

### API

| Endpoint | Parameters | Returns |
|----------|------------|---------|
| `GET /api/chains` | | Supported chains and their token lists |
| `GET /api/detect` | `address` | `chain`: the chain used by default, or `null`. `chains`: every chain the address is valid on (a `0x...` address fits BSC, Ethereum and Base) |
| `GET /api/balances` | `address`, optional `chain`, `tokens=1,3,4` or `token=<contract>` | Balances, with USD for the native coin |
| `GET /api/history` | `address`, optional `chain`, `view` (1-200, default 10) | Latest transactions, newest first |

Errors come back as `{"detail": "message"}`: status 400 for a bad request, 502 when a node or API fails.

## Requirements

- Python 3.7 or newer (3.8 or newer for the web app)
- Optional: [`certifi`](https://pypi.org/project/certifi/). Only needed if you get SSL certificate errors (see Troubleshooting).

## Usage

On **Windows**, use `py` (or `python`). On **macOS / Linux**, use `python3`.

### All tokens in the list

```bash
py scan.py 0xYourAddress
```

```
Chain:   BNB Smart Chain
Address: 0xYourAddress
  1. BNB    0.5 (350.00 USD)
  2. USDT   100.25
  3. USDC   0
  4. BUSD   0
  5. FDUSD  0
  6. DAI    0
  7. ETH    0
  8. BTCB   0
  9. CAKE   0
```

The number next to each token is what you use with `list=`.

The USD value is shown for the native coin only (BNB, ETH, TRX). It uses the current price from Chainlink's price feeds, so it needs no API key: BNB / USD and TRX / USD on BSC, and ETH / USD on Ethereum and on Base. If the price can't be read or is out of date (more than an hour old; 75 minutes on Ethereum, whose feed updates hourly), the balance still shows, with `(USD unavailable: <reason>)` next to it.

A Tron address works the same way:

```bash
py scan.py TYourAddress list=1,2
```

```
Chain:   Tron
Address: TYourAddress
  1. TRX   1000 (320.00 USD)
  2. USDT  100.25
```

For Ethereum or Base, add `chain=`. Without it, a `0x...` address is checked on BSC, and the output says how to pick another chain.

```bash
py scan.py 0xYourAddress chain=eth list=1,2,3
py scan.py 0xYourAddress chain=base
```

```
Chain:   Ethereum
Address: 0xYourAddress
  1. ETH   0.5 (1,250.00 USD)
  2. USDT  100.25
  3. USDC  0
```

On every chain, token 1 is the native coin, 2 is USDT and 3 is USDC.

### Only some tokens

```bash
py scan.py 0xYourAddress list=1,2
```

```
Chain:   BNB Smart Chain
Address: 0xYourAddress
  1. BNB   0.5 (350.00 USD)
  2. USDT  100.25
```

> **PowerShell:** commas have a special meaning there, so put quotes around it: `"list=1,2"`. Without quotes, the script also handles PowerShell's split form, but quoting is the safest.

### A token that isn't in the list

```bash
py scan.py 0xYourAddress token=0x1D2F0da169ceB9fC7B3144628dB156f3F6c60dBE
```

The script reads the token's symbol and decimals from the contract.

### Transaction history

```bash
py scan.py TYourAddress mode=history           # latest 10
py scan.py TYourAddress mode=history view=20   # latest 20
```

```
Latest 10 transactions (times in UTC):
  ...
  5. 2026-11-04 01:15:00 (42 min ago)  OUT       100  USDT                to TRecipientAddress
     https://tronscan.org/#/transaction/<transaction id>
```

- Tokens that aren't in the chain's token list are hidden, because they may be fake, even if they're named USDT. To see a real token, add it to the list.
- USDT transfers of 0.1 or less are hidden, and so are USDC ones on Ethereum and Base. BNB, ETH and TRX transfers are always shown, however small.
- The filters run before counting, so `view=10` means 10 transactions that pass them. If too many have to be skipped, the search stops after 10 pages per source and says older transactions may exist.
- **Never copy an address from your history to send money.** Scammers send tiny amounts from look-alike addresses so that you'll paste the wrong one (address poisoning).

**Tron** needs no key; history comes from TronGrid's public API.
- It lists TRX, TRC20 and TRC10 transfers, plus other account activity such as resource delegation.
- TRX moved by a smart contract (internal transfers) isn't shown.
- TRC10 amounts are raw numbers, because the response doesn't include their decimals.

**BSC and Ethereum** need a free [NodeReal](https://nodereal.io) API key, because public nodes can't list an address's transactions. Both chains use the same key.
- It lists BNB or ETH transfers (including ones moved by smart contracts), BEP20 or ERC20 transfers, and other contract calls.
- Each check uses at least 6 NodeReal calls, and more if many rows are filtered out. On the free plan, that's at most about 220 checks a day in total for both chains, based on NodeReal's published prices.

**Base** needs a free [Alchemy](https://www.alchemy.com) API key, because NodeReal's history API doesn't cover Base. Use the key of an Alchemy app that has Base Mainnet enabled.
- It lists ETH transfers (including ones moved by smart contracts), ERC20 transfers and other contract calls.
- Failed transactions aren't marked `FAILED`, because Alchemy's response doesn't say whether a transaction failed.
- Each check uses at least 6 Alchemy calls, and more if many rows are filtered out.

To set up the keys, copy `.env.example` to `.env` and fill in the keys you need. Git ignores `.env`, so create it on each computer you use. (On Vercel, set them as environment variables instead; see Deploy to Vercel.)

The `.env` file has one line per key:

```
NODEREAL_API_KEY=your_nodereal_key
ALCHEMY_API_KEY=your_alchemy_key
```

### All options

| Option | Example | Meaning |
|--------|---------|---------|
| *(address)* | `0x173f...ae83` | Wallet to check. If you leave it out, the script asks for it. |
| `list=` | `list=1,3,4` | Only show these token numbers. |
| `token=` | `token=0x55d3...7955` | Show one token by contract address. |
| `mode=` | `mode=history` | `default` shows assets; `history` shows transactions. |
| `view=` | `view=20` | How many transactions to show with `mode=history`, from 1 to 200. Default is 10. |
| `chain=` | `chain=eth` | Which chain to use: `bsc`, `eth`, `base` or `tron`. By default it's detected from the address, and `0x...` addresses use `bsc`. |

Run `py scan.py help` to see this from the command line.

## Editing the token list

Each chain has its own token list in [`tokens/`](tokens/): [`bsc.json`](tokens/bsc.json), [`eth.json`](tokens/eth.json), [`base.json`](tokens/base.json) and [`tron.json`](tokens/tron.json). For example:

```json
[
  { "symbol": "BNB",  "native": true, "decimals": 18 },
  { "symbol": "USDT", "contract": "0x55d398326f99059fF775485246999027B3197955", "decimals": 18 }
]
```

- The order of the entries sets their numbers for `list=`. If you insert a token in the middle, the numbers after it shift.
- `"native": true` marks the chain's own coin (BNB, ETH, TRX), which has no contract.
- `"min_history_amount": "0.1"` hides history transfers of that amount or less. It's optional. USDT has it on every chain, and USDC on Ethereum and Base, where 0-value USDC transfers are a common address-poisoning trick.
- Decimals differ between chains: USDT has 18 on BSC and 6 on Ethereum, Base and Tron.
- Tether doesn't issue USDT on Base itself. The USDT in the Base list is Ethereum's USDT moved over Base's official bridge.
- Get contract addresses from [bscscan.com](https://bscscan.com), [etherscan.io](https://etherscan.io), [basescan.org](https://basescan.org) or [tronscan.org](https://tronscan.org). Copy-cat tokens often use the same name, so make sure it's the official contract. The same token has a different contract on each chain.

## Project layout

```
scan.py            command-line entry point
scanner.py         checks shared by the command line and the web app
api/
  index.py         web app: serves the page and the JSON API (FastAPI)
web/
  index.html       the page (plain HTML/JS, no build step)
vercel.json        Vercel deployment settings
requirements.txt   web app dependencies (the command line needs none)
chains/
  __init__.py      chain registry (CHAINS) - add new chains here
  base.py          Chain interface + token list loading
  evm.py           EVM chains (BSC, Ethereum, Base, ...) via JSON-RPC; history via NodeReal or Alchemy
  tron.py          Tron via a node's HTTP API
  http.py          shared HTTPS helper
tokens/
  bsc.json         token list for BNB Smart Chain
  eth.json         token list for Ethereum
  base.json        token list for Base
  tron.json        token list for Tron
```

### Adding a chain

**Another EVM chain** (Polygon, Arbitrum, ...) uses the same code as BSC, Ethereum and Base:

1. Create `tokens/polygon.json`, with the native coin first.
2. Add one line to `CHAINS` in [`chains/__init__.py`](chains/__init__.py):
   ```python
   "polygon": EvmChain("Polygon", "polygon.json", rpc_url="https://polygon-bor-rpc.publicnode.com"),
   ```
3. Run `py scan.py 0xYourAddress chain=polygon`.

Optional settings, as used by the chains already in `CHAINS`:
- `native_usd_feed=`: that chain's Chainlink feed for the native coin, to show its USD value. If the feed updates less often than hourly, also set `native_usd_max_age=` (seconds).
- `history_api=`: where `mode=history` gets transactions, e.g. `Alchemy("https://polygon-mainnet.g.alchemy.com/v2/")` or `NodeReal(...)` (NodeReal supports BSC and Ethereum only).
- `explorer_tx_url=`: the block explorer's transaction link, for history.

`0x...` addresses are detected as BSC because it's listed first in `CHAINS`, so other EVM chains need `chain=`.

**A non-EVM chain** (Solana, ...) needs its own module:

1. Create a module like [`chains/tron.py`](chains/tron.py), with a class that subclasses `chains.base.Chain` and implements `is_valid_address`, `native_balance_raw`, `token_balance_raw` and `token_info`. You can use `chains.http.post_json` for HTTP requests.
2. Register it in `CHAINS` and add its token list to `tokens/`.
3. To support `mode=history`, also implement `history` and `tx_url`.

## Troubleshooting

**`CERTIFICATE_VERIFY_FAILED`** (mostly macOS with the python.org installer). Do one of these:

```bash
pip3 install certifi
```

or run `Install Certificates.command` from `/Applications/Python 3.x/`.

**`invalid ... address`** or **`not a valid address`**: BSC, Ethereum and Base addresses are `0x` followed by 40 hexadecimal characters. Tron addresses start with `T` and are 34 characters long; a single wrong character fails the checksum.

**Timeouts or rate-limit errors**: the public node is sometimes busy. Wait and try again, or change `rpc_url` for the chain in [`chains/__init__.py`](chains/__init__.py) to another endpoint, e.g. `https://bsc-dataseed1.binance.org` for BSC or `https://mainnet.base.org` for Base.
