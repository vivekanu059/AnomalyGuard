import express from "express";
import { saveSnapshot, getSnapshot } from "../controllers/snapshotController.js";
import { verifyToken } from "../middleware/authMiddleware.js";

const router = express.Router();

// Save snapshot manually
router.post("/save", verifyToken, saveSnapshot);

// Fetch snapshots
router.get("/get", verifyToken, getSnapshot);

export default router;

