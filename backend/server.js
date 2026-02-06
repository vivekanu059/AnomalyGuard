// ===============================================
// server.js (Clean, Optimized, Production-Ready)
// ===============================================

import express from "express";
import http from "http";
import mongoose from "mongoose";
import dotenv from "dotenv";
import cookieParser from "cookie-parser";
import cors from "cors";
import path from "path";
import { fileURLToPath } from "url";
import { Server } from "socket.io";

import authRouter from "./routes/auth.Routes.js";
import snapshotRouter from "./routes/snapshot.routes.js";

import HealthData from "./models/HealthData.model.js";
import User from "./models/user.js";

dotenv.config();

// Paths
const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

// -----------------------------
// Express Setup
// -----------------------------
const app = express();
app.use(express.json());
app.use(cookieParser());

app.use(
  cors({
    origin: [
      "http://localhost:5500",
      "http://127.0.0.1:5500",
      "http://localhost:3000",
      "http://127.0.0.1:3000",
      "http://localhost:8000",
      "http://127.0.0.1:8000",
    ],
    credentials: true,
  })
);

// -----------------------------
// HTTP + Socket.IO Server Setup
// -----------------------------
const server = http.createServer(app);
const io = new Server(server, {
  cors: { origin: "*", methods: ["GET", "POST"] },
});

app.set("io", io);

// ML secret check
const MODEL_SECRET = process.env.MODEL_SECRET || "super-secret-ml-token";

io.use((socket, next) => {
  const secret =
    socket.handshake.auth?.modelSecret ||
    socket.handshake.query?.modelSecret;

  if (secret && secret === MODEL_SECRET) {
    socket.isModel = true;
  }

  next();
});

// -----------------------------
// SOCKET.IO REAL-TIME LOGIC
// -----------------------------
io.on("connection", (socket) => {
  console.log(`⚡ Socket connected: ${socket.id}, isModel=${!!socket.isModel}`);

  // ========== 1️⃣ Frontend joins room ==========
  socket.on("joinUserRoom", (userId) => {
    if (!userId) {
      console.warn(
        `❌ joinUserRoom called WITHOUT userId from socket ${socket.id}`
      );
      // Do NOT join "undefined" room anymore
      return;
    }

    const roomId = userId.toString().trim();
    socket.join(roomId);
    console.log(`👤 Client ${socket.id} joined room: ${roomId}`);
  });

  // ========== 2️⃣ Python ML sends health data ==========
  socket.on("newReportData", async (data) => {
    try {
      console.log("🔥 Received ML data:", data);

     const { userId, heartRate, spo2, temp, riskScore, anomalies, chartData } = data;


      if (!userId) {
        console.warn("⚠️ ML data missing userId");
        return;
      }

      // Validate vitals
      if (
        heartRate === undefined ||
        spo2 === undefined ||
        temp === undefined ||
        riskScore === undefined
      ) {
        console.warn("⚠️ Incomplete ML payload:", data);
        return;
      }

      // Save to DB
      const userIdStr = userId.toString().trim();
      const newData = await HealthData.create({
        user: userIdStr,
        heartRate,
        spo2,
        temp,
        riskScore,
        anomalies: anomalies || {},
        chartData: chartData || [],
      });

      console.log(`💾 Saved new health record for user ${userIdStr}`);

      // 👉 IMPORTANT CHANGE HERE:
      // Instead of sending only to a room, broadcast to ALL connected frontends
      io.emit("newReportData", newData); // 🔥 broadcast

      console.log(`📡 Emitted live data (broadcast)`);
    } catch (err) {
      console.error("❌ Error processing ML data:", err);
    }
  });

  socket.on("disconnect", (reason) => {
    console.log(`🔌 Socket disconnected: ${socket.id} (${reason})`);
  });
});


// -----------------------------
// ROUTES
// -----------------------------
app.use("/api/auth", authRouter);
app.use("/api/snapshot", snapshotRouter);

// Fetch historical data
app.get("/api/health/:userId", async (req, res) => {
  try {
    const { userId } = req.params;
    const roomId = userId.toString().trim();

    const reports = await HealthData.find({ user: roomId }).sort({
      createdAt: -1,
    });

    res.status(200).json(reports);
  } catch (err) {
    console.error("❌ Error fetching health data:", err);
    res.status(500).json({ error: "Failed to fetch user health data" });
  }
});

// -----------------------------
// FRONTEND STATIC FILES
// -----------------------------
app.use(express.static(path.join(__dirname, "../frontend")));

app.get("/", (req, res) => {
  res.sendFile(path.join(__dirname, "../frontend/index.html"));
});

// -----------------------------
// MONGO + SERVER START
// -----------------------------
const MONGO_URI =
  process.env.MONGO_URI || "mongodb://127.0.0.1:27017/CancerGuard";

mongoose
  .connect(MONGO_URI)
  .then(() => {
    console.log("✅ MongoDB connected");

    const PORT = process.env.PORT || 8000;
    server.listen(PORT, () =>
      console.log(`🚀 Server running on port ${PORT}`)
    );
  })
  .catch((err) => console.error("❌ MongoDB Error:", err));
