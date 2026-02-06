// snapshot.controller.js

import Snapshot from "../models/snapshot.model.js";

// ------------------------------------------------------------
// SAVE SNAPSHOT
// ------------------------------------------------------------
export const saveSnapshot = async (req, res) => {
  try {
    // userId from verifyToken middleware
    const userId = req.user.id;

    const { heartRate, spo2, temp, riskScore, chartData, timestamp } = req.body;

    // Validate required fields based on your model
    if (!heartRate || !spo2 || !temp || !riskScore || !timestamp) {
      return res.status(400).json({
        message: "Missing required fields. Please send complete snapshot data.",
      });
    }

    const snapshot = await Snapshot.create({
      username: userId,
      heartRate,
      spo2,
      temp,
      riskScore,
      chartData: chartData || [],
      timestamp,
    });

    return res.status(201).json({
      message: "Snapshot saved successfully!",
      snapshot,
    });
  } catch (error) {
    console.error("❌ Error saving snapshot:", error);
    return res.status(500).json({ message: "Server error" });
  }
};

// ------------------------------------------------------------
// FETCH SNAPSHOTS FOR LOGGED-IN USER
// ------------------------------------------------------------
export const getSnapshot = async (req, res) => {
  try {
    const userId = req.user.id;

    const snapshots = await Snapshot.find({ username: userId })
      .sort({ createdAt: -1 }); // latest first

    return res.status(200).json({
      message: "Snapshots fetched successfully!",
      snapshots,
    });
  } catch (error) {
    console.error("❌ Error fetching snapshots:", error);
    return res.status(500).json({ message: "Server error" });
  }
};
