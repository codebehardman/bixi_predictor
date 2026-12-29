# Put the service on a server

This guide turns the collector's Google Cloud VM into the full server. Any Ubuntu machine works from step 3 on.

**Size.** The service uses about 0.4 GB of memory, and 1.5 GB more while it retrains each week. Use a machine with
4 GB, such as `e2-medium`. The image is built for x86 processors.

Commands marked **Mac** run on your own computer, in `~/bixi_predictor`. The others run on the server.

## 1. Publish the image

Push to `main`. The CI workflow tests the code and publishes the image. The deploy step is skipped for now.
Then make the image public, so the server can download it: on GitHub, open your profile, **Packages**,
`bixi_predictor`, **Package settings**, **Change visibility**.

## 2. Resize the VM and open the web ports (Mac)

The VM stops for a minute or two, so the snapshots will have a short gap.

```bash
VM=bixi-collector ZONE=us-central1-a REGION=us-central1
IP=$(gcloud compute instances describe $VM --zone $ZONE --format='value(networkInterfaces[0].accessConfigs[0].natIP)')
gcloud compute addresses create bixi-ip --addresses=$IP --region=$REGION     # keep the same address for good
gcloud compute instances stop $VM --zone $ZONE
gcloud compute instances set-machine-type $VM --zone $ZONE --machine-type=e2-medium
gcloud compute instances add-tags $VM --zone $ZONE --tags=bixi-web
gcloud compute firewall-rules create bixi-web --allow=tcp:80,tcp:443 --target-tags=bixi-web
gcloud compute instances start $VM --zone $ZONE
echo "SITE_ADDRESS=${IP//./-}.sslip.io"                                      # a free host name for this address
```

## 3. Prepare the server

```bash
sudo apt-get update && sudo apt-get install -y docker.io docker-compose-v2
sudo usermod -aG docker $USER      # then log out and in again
```

```bash
cd ~/bixi_predictor && git pull --ff-only
mkdir -p data/backups data/model
cat > .env <<END
POSTGRES_PASSWORD=$(openssl rand -hex 24)
SITE_ADDRESS=the address printed in step 2
APP_UID=$(id -u)
APP_GID=$(id -g)
END
chmod 600 .env
```

Edit `.env` to put in the real `SITE_ADDRESS`.

## 4. Copy the model and the station history (Mac)

The trips stay on your computer. The server only needs the summary made from them.

```bash
SERVER=user@host:bixi_predictor/data     # the same user and host as BIXI_SNAPSHOT_SOURCE
docker compose exec -T db pg_dump -U bixi -Fc --data-only -t stations -t station_flow bixi > data/seed.dump
rsync -a data/seed.dump $SERVER/
rsync -a data/model/live.json data/model/live_20* $SERVER/model/
```

## 5. Start it

`run --rm migrate` waits until the tables exist. The restore must come before the other programs start.

```bash
docker compose -f docker-compose.prod.yml run --rm migrate
docker compose -f docker-compose.prod.yml exec -T db pg_restore -U bixi -d bixi --data-only < data/seed.dump
sudo systemctl disable --now bixi-collector      # the container collects from now on
docker compose -f docker-compose.prod.yml up -d
docker compose -f docker-compose.prod.yml logs -f predictor
```

After a minute, open `https://` and your `SITE_ADDRESS`. The first hourly update loads every old snapshot, so it takes longer.

## 6. Deploy on every push

Make a key that is used only for deploys (Mac):

```bash
ssh-keygen -t ed25519 -f ~/.ssh/bixi_deploy -N "" -C github-deploy
```

Add `~/.ssh/bixi_deploy.pub` to `~/.ssh/authorized_keys` on the server. On Google Cloud, add it to the VM's SSH keys
in the console instead, with your server user name as its comment, because Google rewrites that file.

In the GitHub repository, under **Settings, Secrets and variables, Actions**, add:

| Kind | Name | Value |
| --- | --- | --- |
| Secret | `DEPLOY_KEY` | the contents of `~/.ssh/bixi_deploy` |
| Secret | `DEPLOY_KNOWN_HOSTS` | the output of `ssh-keyscan -t ed25519 <server IP>` |
| Variable | `DEPLOY_HOST` | the server IP |
| Variable | `DEPLOY_USER` | your user name on the server |
| Variable | `SITE_URL` | `https://` and your `SITE_ADDRESS` |

`SITE_URL` also turns on the uptime check. GitHub emails you when it fails.

## Looking after it

```bash
docker compose -f docker-compose.prod.yml ps                       # what is running
docker compose -f docker-compose.prod.yml logs --tail 50 scheduler # the hourly, daily and weekly jobs
```

- **Backups** go to `data/backups/`, one per weekday. `python -m ingest.run` on your computer copies them, together with
  new snapshots, so a lost server does not lose them. Run it about once a week.
- **Restore** into an empty database: `pg_restore -U bixi -d bixi --clean --if-exists < data/backups/Mon.dump`, run
  through `docker compose exec -T db` as in step 5.
- **Undo a bad deploy:** `IMAGE=ghcr.io/codebehardman/bixi_predictor:<older commit> docker compose -f docker-compose.prod.yml up -d`
