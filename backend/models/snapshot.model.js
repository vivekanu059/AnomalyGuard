import mongoose from "mongoose";

const snapshotSchema = new mongoose.Schema({
  username:{
    type:mongoose.Schema.Types.ObjectId,
    ref:"User",
    required:true
  },
  
  heartRate: { type: Number, required: true },
  spo2: { type: Number, required: true },
  temp: { type: String, required: true },
  riskScore: { type: Number, required: true },
  chartData: { type: [Number], default: [] },
  timestamp: { type: String, required: true } 
}, { timestamps: true });

export default mongoose.model("Snapshot", snapshotSchema);
