# Put the public CRQ demo online (Oracle Always Free, ₹0)

**Who does this:** Naman (it needs your own accounts). **Time:** about 1–2 hours the first time.
**What you get:** `https://<your-name>.duckdns.org`, a CRQ demo with the **made-up** Evergreen company, a padlock
(HTTPS), and a reset every night.

> **Golden rule:** the demo server only ever has **demo data**. Never copy `evergreen.db`, `backups/` or your
> `.env` to it. CRQ itself refuses to run the public demo unless `DATA_MODE=demo`.

## What is in the box

| Part | What it does |
|---|---|
| `deploy/demo/docker-compose.yml` | Two containers: **CRQ** (demo mode, no port of its own) and **Caddy** (ports 80 and 443) |
| `deploy/demo/Caddyfile` | Caddy gets a free HTTPS certificate (Let's Encrypt) and passes visitors to CRQ. Its log drops visitors' IP addresses and cookies |
| `deploy/demo/demo.env.example` | The settings you fill in (your domain name). Copy to `demo.env`, which is never committed |
| `deploy/demo/reset-demo.sh` | The nightly reset: stops CRQ, makes the demo database fresh, starts CRQ |

In the public demo (`CRQ_PUBLIC_DEMO=on`): visitors share the log-in `demo@crq.example` (shown on the log-in
page; role *analyst*), and sign-up, 2FA, alert sending, backups, new organisations and invitations are switched off.
The AI is off on the server (template explanations).

## Step 1 · Oracle Cloud account (free)

1. Go to **cloud.oracle.com** → *Sign up* (Free Tier).
2. **Home region:** choose **India West (Mumbai)** or **India South (Hyderabad)**. It can't be changed later.
3. Oracle asks for a card **only to check you are a real person**. Always Free resources cost ₹0.
   - **Never** click "Upgrade to Pay As You Go". Free Tier accounts can't be charged for Always Free resources.
   - Only create things marked **"Always Free-eligible"**.
4. Optional safety net: *Billing & Cost Management → Budgets → Create budget*, amount ₹1, alert at 100 %:
   you get an e-mail if anything ever costs money.

## Step 2 · A free server (VM)

1. On your Mac, make an SSH key for the server (once):
   ```sh
   ssh-keygen -t ed25519 -f ~/.ssh/crq-demo -C crq-demo     # press Enter for an empty passphrase, or choose one
   cat ~/.ssh/crq-demo.pub                                   # copy this line
   ```
2. Oracle Console → **Compute → Instances → Create instance**:
   - Name: `crq-demo`
   - Image: **Canonical Ubuntu 24.04** (the *aarch64* one goes with Ampere)
   - Shape: **Ampere → VM.Standard.A1.Flex**, **1 OCPU, 6 GB memory** (Always Free allows up to 4 OCPU / 24 GB in total)
   - Networking: keep "create new virtual cloud network" and **assign a public IPv4 address**
   - SSH keys: *Paste public keys* → paste the line from step 1
   - Boot volume: default (about 47 GB; Always Free allows 200 GB in total)
3. *Create*. If you see **"Out of capacity"**, try another *availability domain*, or try again later (Ampere is popular).
   Plan B: shape **VM.Standard.E2.1.Micro** (also Always Free, but only 1 GB memory: slow builds).
4. Write down the **Public IP address** of the instance.

> Oracle may reclaim an Always Free VM that is almost completely idle for 7 days. A demo with visitors and a nightly
> reset is usually fine; if it ever disappears, repeat steps 2–7 (about 30 minutes).

## Step 3 · Open the web ports (80 and 443)

Two "doors" must be opened, in Oracle **and** on the server.

1. Oracle Console → the instance → *Virtual cloud network* → *Security Lists* → *Default Security List* →
   **Add Ingress Rules**, twice: Source CIDR `0.0.0.0/0`, IP protocol TCP, destination port **80**; same for **443**.
2. Log in to the server and open the same ports in its own firewall:
   ```sh
   ssh -i ~/.ssh/crq-demo ubuntu@<PUBLIC-IP>
   sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
   sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
   sudo netfilter-persistent save
   ```
   Don't open any other port. CRQ's own port (8002) stays inside Docker and is never opened.

## Step 4 · A free domain name (DuckDNS)

Let's Encrypt gives HTTPS certificates to names, not bare IP addresses.

1. Go to **duckdns.org**, sign in (e.g. with GitHub).
2. Add a sub domain, e.g. `crq-demo` → you get `crq-demo.duckdns.org`.
3. Put the server's **Public IP** in "current ip" and click *update ip*.

## Step 5 · Docker and the code on the server

```sh
# on the server
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu
exit                                   # log out and in again so "docker" works without sudo
ssh -i ~/.ssh/crq-demo ubuntu@<PUBLIC-IP>
```

The CRQ repo is **private**, so the server needs a read-only **deploy key** (it can read only this one repo and can't
change anything):

```sh
# on the server
ssh-keygen -t ed25519 -f ~/.ssh/crq_deploy -N "" -C crq-demo-server
cat ~/.ssh/crq_deploy.pub              # copy this line
```

GitHub → **NamanVasani/CRQ → Settings → Deploy keys → Add deploy key**: title `crq-demo-server`, paste the line,
**leave "Allow write access" OFF** → *Add key*. Then:

```sh
# on the server
git clone -c core.sshCommand="ssh -i ~/.ssh/crq_deploy" git@github.com:NamanVasani/CRQ.git
```

## Step 6 · Settings and start

```sh
cd ~/CRQ/deploy/demo
cp demo.env.example demo.env
nano demo.env                          # set CRQ_DEMO_DOMAIN=crq-demo.duckdns.org (your name), save: Ctrl+O, Enter, Ctrl+X
docker compose --env-file demo.env up -d --build     # first build: about 5 minutes
docker compose --env-file demo.env ps                # crq should say "healthy" after a minute
```

Open **https://crq-demo.duckdns.org** on your phone: padlock, log-in page with the demo log-in filled in.

If HTTPS doesn't work: `docker compose --env-file demo.env logs caddy` (usually port 80/443 not open, step 3,
or DuckDNS still has an old IP, step 4).

## Step 7 · The nightly reset

```sh
cd ~/CRQ/deploy/demo
./reset-demo.sh                        # try it once now: "demo reset: done"
crontab -e                             # choose nano; add this line at the end, save:
30 3 * * * /home/ubuntu/CRQ/deploy/demo/reset-demo.sh >> /home/ubuntu/crq-demo-reset.log 2>&1
```

Every night at 03:30 (server time, UTC = 09:00 India time; change `3` to `21` for 03:00 India time) the demo
database is thrown away and made again from the fictional data. Check the next morning:
`tail ~/crq-demo-reset.log`.

## Updating the demo later

```sh
cd ~/CRQ && git pull && cd deploy/demo && docker compose --env-file demo.env up -d --build
```

## Switching it off

`cd ~/CRQ/deploy/demo && docker compose --env-file demo.env down` (add `-v` to delete the demo data too).
To remove everything: terminate the instance in the Oracle Console and delete the deploy key on GitHub.

## When it works

Put the link in `docs/evidence/S9/S9-T3-demo.md` (section "Live link"). Then check on your phone:
the page opens with a padlock, you can log in with the demo log-in, and the next morning your changes are gone.
