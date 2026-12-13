#!/usr/bin/env bash
# Build, seal and replay a headless vWorkbench release in disposable Docker containers.
set -euo pipefail

# Parse the whole runner before starting a long build. Editing the checkout
# during a run must not change the unread tail of this shell script.
main() {
usage() {
    printf 'Usage: %s [--prepare-only] INPUT_DIR NEW_OUTPUT_DIR\n       %s --list-inputs\n' "${0##*/}" "${0##*/}"
    printf 'INPUT_DIR contains keys/{epel,nodesource,gh-current} and rpms/*.rpm.\n'
    printf 'Requires Docker linux/amd64, Python 3, and the exact signed RPM archive.\n'
}
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
case ${1:-} in
    -h|--help) usage; exit 0 ;;
    --list-inputs)
        if [[ $# != 1 ]]; then usage >&2; exit 2; fi
        exec python3 -B "$root/bin/docker-release-steps.py" list-inputs
        ;;
esac
prepare_only=false
if [[ ${1:-} == --prepare-only ]]; then prepare_only=true; shift; fi
if [[ $# != 2 ]]; then usage >&2; exit 2; fi
inputs=$(cd -- "$1" && pwd -P)
[[ -d $inputs/keys && -d $inputs/rpms ]] || { echo 'Input archive must contain keys/ and rpms/' >&2; exit 2; }
key=almalinux-9.9-x86_64
profile=$key-docker
runtime_image=${VWORKBENCH_IMAGE:-vworkbench:almalinux-9.9}
mapfile -t config < <(python3 -B - "$root/deploy.versions.yaml" "$key" <<'PY'
import json, re, sys
with open(sys.argv[1]) as source:
    config = json.load(source)['docker'][sys.argv[2]]
assert re.fullmatch(r'docker\.io/library/almalinux:9\.9@sha256:[0-9a-f]{64}', config['image'])
assert config['version'] == '9.9' and config['platform'] == 'linux/amd64'
for field in ('image_id', 'platform_manifest'):
    assert re.fullmatch(r'sha256:[0-9a-f]{64}', config[field])
assert re.fullmatch(r'locks/docker/[a-zA-Z0-9._-]+\.json', config['release_inputs'])
print(*(config[k] for k in ('image', 'platform', 'image_id', 'platform_manifest', 'release_inputs')), sep='\n')
PY
)
[[ ${#config[@]} == 5 ]] || { echo 'Invalid locked Docker configuration' >&2; exit 2; }
read -r image platform image_id platform_manifest plan <<< "${config[*]}"
mkdir -- "$2"
out=$(cd -- "$2" && pwd -P)
exec > >(tee -a "$out/run.log") 2>&1
builder= target= keep_target=false
phase= phase_start=0
printf 'phase\tseconds\tstatus\n' >"$out/timings.tsv"
begin_phase() {
    phase=$1
    phase_start=$SECONDS
}
end_phase() {
    local elapsed=$((SECONDS - phase_start)) status=${1:-ok}
    printf '%s\t%s\t%s\n' "$phase" "$elapsed" "$status" >>"$out/timings.tsv"
    printf 'Timing docker/%s: %ss (%s)\n' "$phase" "$elapsed" "$status"
    phase=
}
cleanup() {
    local status=$?
    trap - EXIT
    if [[ -n $phase ]]; then end_phase "exit-$status"; fi
    # Docker can create a container but fail to start it (e.g. a bad network).
    # Use the CID files even when `docker run` did not print an ID.
    if [[ -s $out/builder-cid ]]; then builder=$(<"$out/builder-cid"); fi
    if [[ -s $out/target-cid ]]; then target=$(<"$out/target-cid"); fi
    if (( status != 0 )) && [[ ${VWORKBENCH_KEEP_FAILED:-0} == 1 ]]; then
        printf 'builder=%s\ntarget=%s\n' "$builder" "$target" >"$out/failed-containers"
        printf 'Retained failed run containers for inspection: %s/failed-containers\n' "$out" >&2
    else
        if [[ -n $builder ]] && docker rm -f "$builder" >/dev/null; then rm -f -- "$out/builder-cid"; fi
        if [[ -n $target ]] && ! $keep_target && docker rm -f "$target" >/dev/null; then rm -f -- "$out/target-cid"; fi
    fi
    if (( status != 0 )); then printf 'Docker release failed (%s). See %s/run.log\n' "$status" "$out" >&2; fi
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# The classic store reports a config ID; the containerd store reports a
# manifest ID. Both pins describe the same image from the pinned registry index.
begin_phase base-image
if ! docker image inspect "$image" >/dev/null 2>&1; then
    docker pull --platform "$platform" "$image"
fi
inspect_fmt='{{.Id}} {{.Os}}/{{.Architecture}}'
if [[ $(docker image inspect --format "$inspect_fmt" "$image") != "$image_id $platform" ]] &&
   [[ $(docker image inspect --platform "$platform" --format "$inspect_fmt" "$image") != "$platform_manifest $platform" ]]; then
    echo 'Locked Docker image identity or platform mismatch' >&2
    exit 1
fi
end_phase
start() {
    # The build's isolated smoke tests and the deployer's RPM transaction both
    # need unshare. Only use these settings on dedicated test containers.
    docker run -d --cidfile "$2" --platform "$platform" --pull never --network "$1" \
        --cap-add SYS_ADMIN --security-opt seccomp=unconfined "$image" sleep infinity
}
repo_files=(deploy.sh deploy.versions.yaml "$plan" moore.txt.tgz README.md
            .vimrc .zshrc .zshenv .p10k.zsh .tmux.conf .tmuxinator.development.yml
            bin/docker-entrypoint.sh bin/docker-release-steps.py bin/build-payload.py bin/deploy-full.py bin/deploy-lock.py bin/deploy-desktop.py
            bin/install-uv.sh bin/compile-python-almalinux.sh bin/imageocr.py bin/transcode-mkv-to-mp4-high-compatability-mode.sh
            bin/with-vworkbench-secret.sh bin/python-env-common.sh bin/ai.sh locks/npm vworkbench)
seed() {
    local container=$1 repo=$2
    docker exec "$container" install -d "$repo" /inputs
    tar -C "$root" --exclude=__pycache__ -cf - -- "${repo_files[@]}" | docker exec -i "$container" tar -C "$repo" -xf -
    docker cp "$inputs/keys" "$container:/inputs/"
    docker cp "$inputs/rpms" "$container:/inputs/"
}
steps() {
    local container=$1 repo=$2 action=$3
    docker exec -w "$repo" "$container" python3 -B bin/docker-release-steps.py "$action"
}
user_exec() {
    local container=$1 repo=$2; shift 2
    docker exec -u workbench -e HOME=/home/workbench -w "$repo" "$container" "$@"
}

begin_phase seed-containers
printf 'Preparing locked %s builder and offline target\n' "$image"
builder=$(start "${VWORKBENCH_DOCKER_BUILD_NETWORK:-bridge}" "$out/builder-cid")
target=$(start none "$out/target-cid")
source_repo=/repo
target_repo=/home/workbench/.dotfiles
seed "$builder" "$source_repo"
seed "$target" "$target_repo"
end_phase
begin_phase prepare-base
steps "$target" "$target_repo" base
end_phase
begin_phase prepare-builder
steps "$builder" "$source_repo" builder
end_phase
if $prepare_only; then
    echo 'PASS: stock, prepared base and builder inventories match the lock; no payload built.'
    exit 0
fi

begin_phase register-inventories
docker exec "$builder" bash -ec 'useradd -m -u 1000 -s /bin/bash workbench; install -d -o workbench -g workbench /bundle'
steps "$builder" "$source_repo" register
end_phase
begin_phase build-payload
if ! user_exec "$builder" "$source_repo" ./deploy.sh build-payload /bundle "$profile-base" "$profile-result"; then
    docker cp "$builder:/bundle/build-report.json" "$out/" || true
    exit 1
fi
end_phase
echo 'Payload build succeeded. Assembling signed RPMs and sealing the bundle.'
begin_phase assemble-rpms
steps "$builder" "$source_repo" assemble
end_phase
begin_phase seal
docker exec -w "$source_repo" "$builder" bash -ec '
    ./deploy.sh seal-full "$1" /bundle >/seal-review.json
    ./deploy.sh seal-full "$1" /bundle --write
    python3 -c "import json,sys; p=sys.argv[1]; assert json.load(open(\"/seal-review.json\"))[\"full_deployments\"][p] == json.load(open(\"deploy.versions.yaml\"))[\"full_deployments\"][p]" "$1"
' bash "$profile"
end_phase

begin_phase export
echo 'Exporting sealed artifacts.'
mkdir "$out/bundle"
for file in payload.tar sbom.cdx.json deployment.json build-report.json rpms; do
    docker cp "$builder:/bundle/$file" "$out/bundle/"
done
docker cp "$builder:/seal-review.json" "$out/"
docker cp "$builder:$source_repo/deploy.versions.yaml" "$out/"
# The builder is no longer needed. Let the daemon reclaim its writable layer
# before making another copy of the bundle and extracting the target release.
if [[ ${VWORKBENCH_KEEP_FAILED:-0} != 1 ]]; then
    docker rm -f "$builder" >/dev/null
    rm -f -- "$out/builder-cid"
    builder=
fi
end_phase
begin_phase seed-offline-target
echo 'Copying sealed artifacts to the offline target.'
docker cp "$out/bundle" "$target:/bundle"
docker cp "$out/deploy.versions.yaml" "$target:$target_repo/"
docker exec "$target" bash -ec '
    useradd -M -d /home/workbench -u 1000 -s /bin/bash workbench
    printf "%s\n" "workbench ALL=(root) NOPASSWD: /usr/bin/unshare --net -- rpm --upgrade --replacepkgs *" >/etc/sudoers.d/vworkbench-container-test
    chmod 0440 /etc/sudoers.d/vworkbench-container-test
    visudo -cf /etc/sudoers.d/vworkbench-container-test
    chown -R workbench:workbench /home/workbench
    chmod -R a+rX /bundle
    rm -rf /inputs
'
end_phase
begin_phase replay
echo 'Running offline preflight, install, first-use tests and redeploy.'
user_exec "$target" "$target_repo" python3 -B bin/docker-release-steps.py replay
end_phase
begin_phase publish
echo 'Offline replay passed. Publishing the local runtime image.'
# Keep the published runtime lean and remove installation-only sudo access.
# Compose uses this image without the build/deploy container's extra capabilities.
docker exec "$target" rm -rf /bundle /etc/sudoers.d/vworkbench-container-test
docker commit \
    --change 'USER workbench' \
    --change 'WORKDIR /home/workbench' \
    --change 'ENV HOME=/home/workbench PATH=/home/workbench/.local/share/vworkbench/current/bin:/usr/local/bin:/usr/bin:/bin' \
    --change 'ENTRYPOINT ["/bin/bash", "/home/workbench/.dotfiles/bin/docker-entrypoint.sh"]' \
    --change 'CMD ["shell"]' \
    "$target" "$runtime_image" >"$out/image-id"
printf '%s\n' "$runtime_image" >"$out/image-name"
printf '%s\n' "$target" >"$out/container-id"
keep_target=true
rm -f -- "$out/target-cid"
end_phase
printf 'PASS: headless vWorkbench deployed to %s\nLocal image: %s\nRelease artifacts: %s\n' "$target" "$runtime_image" "$out"
}
main "$@"
