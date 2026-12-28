# Immich on a home Mac, reachable from anywhere

A self-hosted alternative to Google Photos and iCloud Photos: your originals stay on a Mac at home, the phone app works from anywhere over HTTPS, no VPN app is needed, and there is no new monthly bill.

![Architecture](docs/architecture.svg)

## Step-by-step setup

The complete configuration, in order, from a bare Mac to photos on your phone. Each step ends with a **check**; don't move on until it passes.

Written from a build on an Intel Mac mini, macOS 15, Immich v4, in December 2026. Menus, versions and prices change.

**Contents**

- [Before you start](#before-you-start)
- [Step 1: Keep the Mac awake](#step-1-keep-the-mac-awake)
- [Step 2: Install the container engine](#step-2-install-the-container-engine)
- [Step 3: Install Immich](#step-3-install-immich)
- [Step 4: Add your existing photos, read-only](#step-4-add-your-existing-photos-read-only)
- [Step 5: Configure Immich](#step-5-configure-immich)
- [Step 6: Create the free cloud server](#step-6-create-the-free-cloud-server)
- [Step 7: Point your hostname at the server](#step-7-point-your-hostname-at-the-server)
- [Step 8: Connect the Mac and the server with WireGuard](#step-8-connect-the-mac-and-the-server-with-wireguard)
- [Step 9: Add HTTPS with Caddy (on the VM)](#step-9-add-https-with-caddy-on-the-vm)
- [Step 10: Start everything by itself after a reboot](#step-10-start-everything-by-itself-after-a-reboot)
- [Step 11: Lock it down](#step-11-lock-it-down)
- [Step 12: Set up the iPhone](#step-12-set-up-the-iphone)
- [Step 13: Back it up](#step-13-back-it-up)
- [Optional: tidy the folders on disk](#optional-tidy-the-folders-on-disk)
- [Optional: one album per person](#optional-one-album-per-person)
- [Keeping it healthy](#keeping-it-healthy)

## Before you start

You need:

- A Mac that can stay on (macOS 14 or later), with enough disk for your photos plus 10–20% for thumbnails and video transcodes
- An Oracle Cloud account (Always Free; a card is needed for verification)
- A hostname: your own domain, or a free one such as DuckDNS
- A second drive for backups

Replace these placeholders throughout. **Never put private keys, `.env` files or passwords in Git or a chat.**

| Placeholder | Meaning |
|---|---|
| `photos.example.com` | your hostname |
| `<VM_PUBLIC_IP>` | the VM's reserved public IP |
| `<USER>` | your macOS short username |
| `<VM_PUBLIC_KEY>`, `<MAC_PUBLIC_KEY>` | WireGuard public keys |

**Apple Silicon Mac?** Use Homebrew instead of MacPorts, and `/opt/homebrew` wherever this guide says `/opt/local`. That path is untested.

---

## Step 1: Keep the Mac awake

```zsh
sudo pmset -a sleep 0
sudo pmset -a disksleep 0
sudo pmset -a autorestart 1     # power back on after a power cut
```

In System Settings:

- **Users & Groups → Automatic login** for your user. FileVault must be off for this, which means anyone with the Mac in their hands can read the disk. Decide which matters more to you.
- **General → Software Update:** turn off automatic restarts.

**Check:** `pmset -g` shows `sleep 0` and `autorestart 1`.

## Step 2: Install the container engine

I use OrbStack, but any Docker-compatible container engine with Compose v2 (such as Docker Desktop) should work. I have only tested OrbStack.

1. Download [OrbStack](https://orbstack.dev) for your chip and move it to Applications.
2. Open it, then **Settings → General → Start at login**.

**Check:** `docker compose version` prints version 2 or later.

## Step 3: Install Immich

```zsh
mkdir -p ~/immich/library && cd ~/immich
curl -fLO https://github.com/immich-app/immich/releases/latest/download/docker-compose.yml
curl -fL -o .env https://github.com/immich-app/immich/releases/latest/download/example.env
openssl rand -hex 24      # this is your database password
```

Edit `.env` (template: [`config/env.example`](config/env.example)) and leave the other lines as downloaded:

```
UPLOAD_LOCATION=/Users/<USER>/immich/library
DB_DATA_LOCATION=pgdata
DB_PASSWORD=<the password you just generated>
TZ=Etc/UTC   # use your time zone
```

At the bottom of `docker-compose.yml`, add `pgdata:` under `volumes:`. The database must live in a named volume; it will not start from a Mac folder.

```yaml
volumes:
  model-cache:
  pgdata:
```

```zsh
chmod 600 .env
docker compose up -d
```

**Check:** `docker compose ps` shows four healthy containers. Then open `http://localhost:2283` and create the admin account with a long, unique password, because it will face the internet.

## Step 4: Add your existing photos, read-only

Create `~/immich/docker-compose.override.yml`:

```yaml
services:
  immich-server:
    volumes:
      - /Users/<USER>/Pictures/MyPhotos:/mnt/photos:ro
```

If you want to rename or regroup your folders, [do that first](#optional-tidy-the-folders-on-disk).

`:ro` means Immich can read your originals but cannot change or delete them. It also means edits to details such as location are not saved for these photos.

```zsh
docker compose up -d
docker compose exec immich-server ls /mnt/photos
```

If you see "permission denied", allow OrbStack under **System Settings → Privacy & Security**, then `docker compose restart immich-server`.

In Immich: **Administration → External Libraries → Create library**, add the import path `/mnt/photos`, then **Scan**. Don't point it at a `.photoslibrary` package; export the originals to a normal folder first.

**Check:** photos appear in the timeline.

### Optional: OneDrive folders, without a second library on disk

In OneDrive, set each folder to **Always keep on device**. Add a mount per folder to the override file:

```yaml
      - /Users/<USER>/Library/CloudStorage/OneDrive-<ORG>/<FOLDER>:/mnt/onedrive/<name>:ro
```

Run `docker compose up -d`, create a **second** external library with `/mnt/onedrive/<name>` as its import path, and add the exclusion patterns `**/desktop.ini`, `**/~$*` and `**/.*`.

## Step 5: Configure Immich

| Setting | Where | What to set |
|---|---|---|
| Job concurrency | Administration → Settings → Job Settings | For the first import on a 6-core Mac, about 4 each for thumbnails, smart search and face detection |
| Faces | Administration → Settings → Machine Learning → Facial Recognition | Keep the defaults. If look-alikes get mixed up, lower the maximum distance |
| Database backup | Administration → Settings → Backup | Make sure it is on |
| External domain | Administration → Settings → Server | `https://photos.example.com` (after step 9) |

Then wait. Watch **Administration → Job Queues**; on an Intel Mac mini, allow 6–15 hours for about 100 GB. When the queues are empty:

- Name faces under **Explore → People**, and merge any person who appears twice.
- If some photos or videos still lack thumbnails or faces, run that job again with **Missing**.

## Step 6: Create the free cloud server

On the Mac, make an SSH key:

```zsh
ssh-keygen -t ed25519 -f ~/.ssh/oracle_photos -C "photos-vm"
cat ~/.ssh/oracle_photos.pub
```

At [Oracle Cloud Free Tier](https://www.oracle.com/cloud/free/), pick the home region nearest you (it can't be changed later), and don't upgrade to Pay As You Go. Then **Compute → Instances → Create**:

- Shape `VM.Standard.E2.1.Micro` (choose this first)
- Image: Ubuntu 22.04 or 24.04, x86_64
- A public subnet with a public IPv4 address
- Paste your public SSH key

Give it a **reserved** public IP (Networking → Reserved public IPs), so the address never changes.

Open these in the subnet's security list, source `0.0.0.0/0`: **TCP 80, TCP 443, UDP 51820**.

Ubuntu on Oracle has its own firewall too. Connect with `ssh -i ~/.ssh/oracle_photos ubuntu@<VM_PUBLIC_IP>` and run:

```bash
sudo apt update && sudo apt -y upgrade
sudo fallocate -l 1G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
sudo iptables -I INPUT 1 -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 1 -p tcp --dport 443 -j ACCEPT
sudo iptables -I INPUT 1 -p udp --dport 51820 -j ACCEPT
sudo DEBIAN_FRONTEND=noninteractive apt -y install iptables-persistent
sudo netfilter-persistent save
```

**Check:** you can log in again after `sudo reboot`.

## Step 7: Point your hostname at the server

Add an **A record** for `photos` with the value `<VM_PUBLIC_IP>`. With DuckDNS, paste the IP into the "current ip" box.

**Check:** `dig +short photos.example.com` prints the IP.

## Step 8: Connect the Mac and the server with WireGuard

**On the VM**, make its key:

```bash
sudo apt -y install wireguard
umask 077
wg genkey | sudo tee /etc/wireguard/server.key | wg pubkey | sudo tee /etc/wireguard/server.pub
sudo chmod 600 /etc/wireguard/server.key
```

The line printed is `<VM_PUBLIC_KEY>`.

**On the Mac**, install [MacPorts](https://www.macports.org/install.php) (after `xcode-select --install`), then:

```zsh
sudo port install wireguard-tools
mkdir -p ~/wg && cd ~/wg
umask 077
wg genkey | tee mac.key | wg pubkey > mac.pub
cat mac.pub        # <MAC_PUBLIC_KEY>
```

**On the VM:**

```bash
sudo tee /etc/wireguard/wg0.conf >/dev/null <<EOF
[Interface]
Address = 10.8.0.1/24
ListenPort = 51820
PrivateKey = $(sudo cat /etc/wireguard/server.key)

[Peer]
PublicKey = <MAC_PUBLIC_KEY>
AllowedIPs = 10.8.0.2/32
EOF
sudo chmod 600 /etc/wireguard/wg0.conf
sudo systemctl enable --now wg-quick@wg0
```

**On the Mac:**

```zsh
sudo mkdir -p /opt/local/etc/wireguard
sudo tee /opt/local/etc/wireguard/wg0.conf >/dev/null <<EOF
[Interface]
Address = 10.8.0.2/24
PrivateKey = $(cat ~/wg/mac.key)

[Peer]
PublicKey = <VM_PUBLIC_KEY>
Endpoint = <VM_PUBLIC_IP>:51820
AllowedIPs = 10.8.0.1/32
PersistentKeepalive = 25
EOF
sudo chmod 600 /opt/local/etc/wireguard/wg0.conf
sudo /opt/local/bin/wg-quick up wg0
```

**Check, from the VM:** `sudo wg show` shows a recent handshake, and `curl http://10.8.0.2:2283/api/server/ping` returns `{"res":"pong"}`.

## Step 9: Add HTTPS with Caddy (on the VM)

```bash
sudo apt install -y debian-keyring debian-archive-keyring apt-transport-https curl gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt update && sudo apt install -y caddy

sudo tee /etc/caddy/Caddyfile >/dev/null <<'EOF'
photos.example.com {
    reverse_proxy 10.8.0.2:2283
}
EOF
sudo systemctl reload caddy
```

**Check:** `https://photos.example.com` shows the Immich login with a valid certificate. Now set the external domain from step 5.

## Step 10: Start everything by itself after a reboot

The server side already does. On the Mac, install the two launch files. First get a copy of this repository, and stay in that folder for the commands that follow:

```zsh
git clone https://github.com/karthikeyan-mac/immich-home-server.git ~/immich-home-server
cd ~/immich-home-server

# WireGuard at boot (Apple Silicon: use com.local.wg-quick.homebrew.plist)
sudo cp config/com.local.wg-quick.plist /Library/LaunchDaemons/com.local.wg-quick.plist
sudo chown root:wheel /Library/LaunchDaemons/com.local.wg-quick.plist
sudo chmod 644 /Library/LaunchDaemons/com.local.wg-quick.plist

# Reopen OrbStack if it stops
mkdir -p ~/Library/LaunchAgents
cp config/com.local.orbstack-keepalive.plist ~/Library/LaunchAgents/
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.local.orbstack-keepalive.plist
```

**Check:** restart the Mac, touch nothing for five minutes, then open the site from your phone. This test has not yet been recorded as passed on the original build, so do run it.

## Step 11: Lock it down

Your login page is on the public internet, so do this before you start using it. First check these:

- **Immich:** a long, unique password for every account. Remove shared links you no longer need.
- **Cloud server:** SSH by key only. `sudo sshd -T | grep -i passwordauthentication` should say `no`. If your home IP is fixed, allow port 22 from that address only.
- **Mac:** the cloud server can reach anything on the Mac that listens on the network, not just Immich. In **System Settings → General → Sharing**, turn off Remote Login, Screen Sharing and File Sharing unless you need them. Turn on the firewall (**Network → Firewall**), but not "Block all incoming connections", then repeat the check in step 8.
- **DNS:** turn on two-factor sign-in where your hostname is managed.
- **Updates:** keep Immich, macOS and the server up to date.

### Limit wrong passwords (on the VM)

[fail2ban](https://github.com/fail2ban/fail2ban) blocks an address for 1 hour after 5 wrong passwords in 10 minutes. Caddy has to write a log for it to read, without request or response headers. On the VM:

```bash
git clone https://github.com/karthikeyan-mac/immich-home-server.git ~/immich-home-server
cd ~/immich-home-server
sudo apt install -y fail2ban
nano config/Caddyfile      # replace photos.example.com with your hostname
sudo cp config/Caddyfile /etc/caddy/Caddyfile
sudo systemctl reload caddy
sudo cp config/fail2ban/immich-caddy.filter.conf /etc/fail2ban/filter.d/immich-caddy.conf
sudo cp config/fail2ban/immich.jail.local /etc/fail2ban/jail.d/immich.local
sudo systemctl restart fail2ban
```

**Check:** `sudo fail2ban-client status immich-caddy` lists the jail. Everyone behind one home connection shares an address, so they are blocked together. To unblock: `sudo fail2ban-client set immich-caddy unbanip <IP>`.

Ubuntu's image also runs `rpcbind`, which this setup does not need: `sudo systemctl disable --now rpcbind.socket rpcbind`.

### Let the server reach Immich and nothing else (on the Mac)

A packet filter rule set lets the cloud server reach only port 2283 on the Mac. It also closes that port to your home network: `http://localhost:2283` still works on the Mac, and phones use the public HTTPS address.

```zsh
cd ~/immich-home-server
sudo zsh config/mac-firewall/install.sh
```

**Check:** the script prints the active rules and `{"res":"pong"}`, and the check in step 8 still passes. After your next restart, run `sudo pfctl -a immich -sr` to confirm the rules loaded; this has not yet been tested on the original build.

To undo: `sudo zsh config/mac-firewall/install.sh remove`.

## Step 12: Set up the iPhone

1. Install **Immich** from the App Store.
2. Server URL: `https://photos.example.com`. Log in.
3. Tap the cloud icon, choose the albums to back up, and turn on background backup.
4. For the first big upload, keep the app open and the phone charging.

**Check:** with Wi-Fi off, you can browse photos and upload one.

## Step 13: Back it up

A photo server is **not** a backup. Keep a second copy of:

| What | Where it is |
|---|---|
| Original photos | your photo folders |
| Phone uploads and database dumps | `~/immich/library` |
| Configuration | `~/immich/.env` and the two compose files |
| Keys | `~/wg`, `~/.ssh/oracle_photos` |

Time Machine can cover these; check that none of them is excluded. If you would rather copy to a second drive every night, there is a draft `rsync` script, **not yet tested on a real drive**. It keeps the old version of a changed file in `_history`; a file you delete on the Mac stays in the backup. From your copy of this repository:

```zsh
cp config/backup-photos.sh ~/immich/
open -e ~/immich/backup-photos.sh      # set DEST (your drive) and ORIGINALS (your photo folder)
DRY=1 zsh ~/immich/backup-photos.sh    # preview: copies nothing
```

When the preview looks right, schedule it for 03:30 each night:

```zsh
mkdir -p ~/Library/LaunchAgents
sed "s/&lt;USER&gt;/$USER/g" config/com.local.photo-backup.plist > ~/Library/LaunchAgents/com.local.photo-backup.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.local.photo-backup.plist
```

After the first night, read `~/immich/backup.log`. If it reports "Operation not permitted", macOS is blocking access to the folder or drive.

**Check:** a `.sql.gz` file appears in `~/immich/library/backups`, and you can restore a photo from the backup drive.

## Optional: tidy the folders on disk

[`config/organize-folders.py`](config/organize-folders.py) renames and groups folders from a table you write. It moves files on the Mac, so **do this before Immich imports them** if you can: to Immich a moved file is a new one, and albums and named people attached to the old one are lost.

1. Edit `PLAN` in the script. The entries in it are examples. Each line is `"current path": "new path"`, relative to `~/Pictures/MyPhotos`, the folder from step 4 (set `PHOTOS_ROOT` for another folder).
2. List every folder and file directly inside each top folder you use. For one that should stay as it is, give the same path twice.
3. Preview, then apply (if you have not reached step 10, first run `git clone https://github.com/karthikeyan-mac/immich-home-server.git ~/immich-home-server` and edit the script in that copy):

```zsh
cd ~/immich-home-server
python3 config/organize-folders.py            # preview and checks
python3 config/organize-folders.py --apply
```

It changes nothing if a source is missing, a destination already exists or a folder has no entry. Applying writes an undo script, `~/organize-undo-<timestamp>.sh`; run it with `zsh` to move everything back.

If Immich had already imported these folders, scan the library again afterwards, wait for the face jobs, then name people and make albums again.

## Optional: one album per person

[`config/person-albums.py`](config/person-albums.py) lists your named people with their photo counts and makes an album only for the ones you pick, through the Immich API. It only prints what it would do until you add `--apply`.

Create an API key (**Account Settings → API Keys**) with `asset.read`, `album.read`, `album.create`, `albumAsset.create` and `person.read`. In your own Terminal:

```zsh
read -rs "IMMICH_API_KEY?API key: " && export IMMICH_API_KEY
cd ~/immich-home-server
python3 config/person-albums.py            # pick people, preview only
```

At the prompt, type numbers such as `1,3,5-8`, or `all`; Enter quits. The preview ends with the `--apply --only ...` command that creates the albums you picked. `--only "Name,Name"` or `--all` skips the question. People with fewer than 5 photos are not listed (`--min-photos` changes that). Two people with the same name share one album, so merge duplicates first.

Delete the key when you are done.

## Keeping it healthy

- **Update Immich:** read the release notes first; see [updating-immich.md](docs/updating-immich.md).
- **Update the VM:** `sudo apt update && sudo apt -y upgrade`
- **Something broke?** Check OrbStack is running, then `docker compose ps` on the Mac and `sudo wg show` on both ends. If the site refuses to connect from one network only, fail2ban may have blocked that address (see [step 11](#step-11-lock-it-down)).
