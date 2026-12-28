FROM scratch
COPY --chmod=0555 reports/probe /probe
COPY --chown=10001:10001 go.mod /tmp/status
USER 10001:10001
ENTRYPOINT ["/probe"]
