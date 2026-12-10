FROM node:20-alpine
WORKDIR /app
COPY package.json ./
RUN npm install --omit=dev
COPY . .
ENV PORT=3001 \
    FLAG_FILE=/flag.txt
EXPOSE 3001
CMD ["node", "server.js"]
