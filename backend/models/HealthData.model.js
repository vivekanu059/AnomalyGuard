// models/healthData.model.js
import mongoose from "mongoose";

const healthDataSchema = new mongoose.Schema({
  user: { type: mongoose.Schema.Types.ObjectId, ref: "User", required: true },
  heartRate: { type: Number, required: true },
  spo2: { type: Number, required: true },
  temp: { type: Number, required: true },
  riskScore: { type: Number, required: true },
  
  anomalies: {
  type: Object,
  default: {}
},
chartData: { type: [Number], default: [] },

}, { timestamps: true });

export default mongoose.model("HealthData", healthDataSchema);
