import axios from "axios";

const BASE_URL = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";

export const getVideos = async () => {
    try {
        const response = await axios.get(`${BASE_URL}/videos`);
        return response.data?.videos || [];
    } catch (error) {
        console.error("Error fetching indexed videos:", error);
        const message =
            error.response?.data?.detail ||
            error.message ||
            "Cannot connect to backend API.";
        throw new Error(message);
    }
};

export const ProcessInput = async (file, url) => {
    try {
        const formData = new FormData();

        if (file) {
            formData.append("file", file);
        } else if (url) {
            formData.append("input_source", url.trim());
        } else {
            throw new Error("Please select a file or provide a video URL.");
        }

        const response = await axios.post(`${BASE_URL}/process`, formData);
        return response.data;
    } catch (error) {
        console.error("Error in ProcessInput:", error);
        const message =
            error.response?.data?.detail ||
            error.response?.data?.error ||
            error.message ||
            "Failed to process video";
        throw new Error(message);
    }
};

export const askQuestion = async (question, videoId = null) => {
    try {
        const params = {
            query: question.trim(),
        };
        if (videoId) {
            params.video_id = videoId;
        }

        const response = await axios.post(`${BASE_URL}/ask`, null, { params });
        return response.data;
    } catch (error) {
        console.error("Error in askQuestion:", error);
        const message =
            error.response?.data?.detail ||
            error.message ||
            "Error getting answer";
        throw new Error(message);
    }
};
