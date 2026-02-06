import User from "../models/user.js";
import jwt from "jsonwebtoken";
import dotenv from "dotenv";
import { asyncHandler } from "../utils/asyncHandler.js";
import { ApiError } from "../utils/apiError.js";
import { ApiResponse } from "../utils/apiResponse.js";

dotenv.config();

// ================= REGISTER =================
const registerUser = asyncHandler(async (req, res) => {
  const { username, password } = req.body;

  if (!username || !password) {
    throw new ApiError(400, "Username and password are required");
  }

  const existing = await User.findOne({ username });
  if (existing) {
    throw new ApiError(400, "User already exists");
  }

  const user = await User.create({ username, password });

  res
    .status(201)
    .json(new ApiResponse(201, { id: user._id, username: user.username }, "User registered successfully"));
});

// ================= LOGIN =================
const loginUser = asyncHandler(async (req, res) => {
  const { username, password } = req.body;

  if (!username || !password) {
    throw new ApiError(400, "Username and password are required");
  }

  const user = await User.findOne({ username });
  if (!user || !(await user.comparePassword(password))) {
    throw new ApiError(401, "Invalid credentials");
  }

  const token = jwt.sign(
    { username: user.username, id: user._id },
    process.env.JWT_SECRET,
    { expiresIn: "1d" } // ✅ fixed typo
  );

  res.cookie("token", token, {
    httpOnly: true,
    maxAge: 24 * 60 * 60 * 1000,
  });

  res
    .status(200)
    .json(new ApiResponse(200, { token, user: { id: user._id, username: user.username } }, "Login successful"));
});

// ================= LOGOUT =================
const logoutUser = asyncHandler(async (req, res) => {
  res.clearCookie("token", { httpOnly: true });
  res.status(200).json(new ApiResponse(200, {}, "Logged out successfully"));
});

export { registerUser, loginUser, logoutUser };
