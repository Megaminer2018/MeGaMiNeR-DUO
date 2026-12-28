#!/bin/bash
source "$(dirname "${BASH_SOURCE[0]}")/h-manifest.conf"
if stats=$(jq -ce --arg version "$CUSTOM_VERSION" '
    now as $now
    | select(.running and (.temp|type)=="number" and (.sensor_timestamp|type)=="number"
             and .sensor_timestamp <= $now and $now-.sensor_timestamp<20)
    | (.pearl.hs / 1000) as $primary | (.z0.hs / 1000) as $secondary
    | {total_khs:$primary, hs:((.pearl.rates // [.pearl.hs])|map(./1000)), hs_units:"khs", algo:"pearlhash", ar:.pearl.user,
       total_khs2:$secondary, hs2:((.z0.rates // [.z0.hs])|map(./1000)), hs_units2:"khs", algo2:"qpow", ar2:.z0.user,
       bus_numbers:(.buses//[.bus]), bus_numbers2:(.buses//[.bus]), temp:(.temps//[.temp]), fan:(.fans//[(.fan//0)]), uptime, ver:$version}
    ' "$(dirname "$CUSTOM_LOG_BASENAME")/status.json" 2>/dev/null); then
    khs=$(jq -r '.total_khs' <<< "$stats")
    khs2=$(jq -r '.total_khs2' <<< "$stats")
else
    stats=null
    khs=0
    khs2=0
fi
