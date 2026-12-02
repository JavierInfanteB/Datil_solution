FROM registry.redhat.io/ubi9/nodejs-22-minimal:latest

USER 0
WORKDIR /app

COPY package.json package-lock.json* ./
RUN npm install --no-audit --no-fund

COPY . .
RUN chown -R 1001:0 /app && chmod -R g=u /app

# Run as a non-root user.
USER 1001

EXPOSE 5173

# Vite binds to VITE_DEV_HOST (a specific internal IP, never 0.0.0.0); see vite.config.ts.
CMD ["npm", "run", "dev"]
