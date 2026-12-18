#!/usr/bin/env bash
# Download the RHP PDFs listed in data/raw/sources.csv (public filings on sebi.gov.in).
set -euo pipefail
cd "$(dirname "$0")/data/raw"
while IFS=, read -r slug pdf page; do
  [ -f "$slug.pdf" ] && continue
  echo "downloading $slug"
  curl -sSfL -A "Mozilla/5.0" -o "$slug.pdf" "$pdf"
  sleep 1
done < sources.csv
