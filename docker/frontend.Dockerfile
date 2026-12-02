FROM registry.access.redhat.com/ubi9/nodejs-22:latest

USER 0
WORKDIR /app

COPY package.json package-lock.json* ./
RUN npm install --no-audit --no-fund

COPY . .
RUN chown -R 1001:0 /app && chmod -R g=u /app

# Run as non-root user.
USER 1001

EXPOSE 5173

CMD ["npm", "run", "dev"]
