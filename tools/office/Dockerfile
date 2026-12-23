# Test-only image: recalculates the example workbook and renders Office files for inspection.
# It is never part of the application image.
FROM debian:trixie-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends libreoffice-calc libreoffice-writer libreoffice-impress poppler-utils fonts-liberation fonts-dejavu-core fonts-crosextra-carlito \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /work
