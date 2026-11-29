#!/bin/sh
set -eu

# Pottery Factory resources are outside this exact project label.
LABEL="org.openj92.project=control-plane-kit-servers"
case "$#:${1:-}" in
  0:|1:--capture) ;;
  2:--compare) [ -r "$2" ] && [ -s "$2" ] || exit 1 ;;
  *) exit 2 ;;
esac

# Check every Docker call before sorting or comparing its output. A failed
# listing is an unknown inventory, even if Docker returned no rows.
daemon=$(docker info --format '{{.ID}}')
[ -n "$daemon" ]
containers=$(docker ps -a --no-trunc --filter "label=$LABEL" --format '{{.ID}}')
networks=$(docker network ls --no-trunc --filter "label=$LABEL" --format '{{.ID}}')
volumes=$(docker volume ls --filter "label=$LABEL" --format '{{.Name}}')

# Docker volumes have no generally available immutable ID. Include their
# creation timestamp when the driver provides one, as well as name and driver.
inventory_rows() {
  printf 'daemon %s\n' "$daemon"
  for id in $containers; do printf 'container %s\n' "$id"; done
  for id in $networks; do printf 'network %s\n' "$id"; done
  for name in $volumes; do
    record=$(docker volume inspect --format '{{.Name}}|{{.Driver}}|{{.CreatedAt}}|{{index .Labels "org.openj92.project"}}' "$name") || return 1
    case "$record" in "$name|"*'|control-plane-kit-servers') ;; *) return 1 ;; esac
    printf 'volume %s\n' "$record"
  done
}
inventory=$(inventory_rows)
ending_daemon=$(docker info --format '{{.ID}}')
[ "$ending_daemon" = "$daemon" ] || { echo 'Docker daemon changed during residue inventory' >&2; exit 1; }
sorted=$(printf '%s\n' "$inventory" | LC_ALL=C sort)
case "${1:-}" in
  --capture) printf '%s\n' "$sorted"; exit 0 ;;
  --compare) printf '%s\n' "$sorted" | diff -u "$2" - >&2 ;;
  '')
    if [ -n "$containers$networks$volumes" ]; then
      printf 'owned Docker residue detected:\n%s\n' "$sorted" >&2
      exit 1
    fi ;;
esac
printf 'control-plane-kit-servers Docker residue audit passed\n'
