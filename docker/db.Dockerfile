# PostgreSQL 15 from the Red Hat registry (runs as non-root uid 26).
FROM registry.redhat.io/rhel9/postgresql-15:latest

# Extra config picked up by the image: restrict listening to the compose-assigned
# internal address (never 0.0.0.0) and enforce SCRAM password hashing.
COPY --chown=26:0 postgresql-cfg/listen.conf /opt/app-root/src/postgresql-cfg/listen.conf

USER 26
