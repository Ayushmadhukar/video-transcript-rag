import { useState, useEffect, useRef } from "react";
import { ProcessInput, askQuestion, getVideos } from "./services/api";

function formatSeconds(sec) {
  if (!sec || isNaN(sec)) return "00:00";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m.toString().padStart(2, "0")}:${s.toString().padStart(2, "0")}`;
}

function App() {
  const [videos, setVideos] = useState([]);
  const [selectedVideoId, setSelectedVideoId] = useState(null);
  const [activeTab, setActiveTab] = useState("chat"); // "chat" or "upload"

  // Per-video chat history: { [videoId]: [ { id, sender, text, timestamp, segments } ] }
  const [chatHistory, setChatHistory] = useState({});

  // Input states
  const [file, setFile] = useState(null);
  const [url, setUrl] = useState("");
  const [uploading, setUploading] = useState(false);
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);

  // UI feedback
  const [errorMessage, setErrorMessage] = useState("");
  const [noticeMessage, setNoticeMessage] = useState("");
  const [openSegments, setOpenSegments] = useState({});

  const chatEndRef = useRef(null);

  // Fetch all videos from Qdrant on load
  const loadVideos = async () => {
    try {
      const vids = await getVideos();
      setVideos(vids);
      setErrorMessage("");
      return vids;
    } catch (err) {
      console.error("Failed to load videos:", err);
      setErrorMessage(err.message || "Cannot connect to backend server.");
      return [];
    }
  };

  useEffect(() => {
    loadVideos().then((vids) => {
      if (vids && vids.length > 0) {
        setSelectedVideoId(vids[0].video_id);
        setActiveTab("chat");
      } else {
        setActiveTab("upload");
      }
    });
  }, []);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [chatHistory, selectedVideoId]);

  const selectedVideo = videos.find((v) => v.video_id === selectedVideoId) || null;

  const handleSelectVideo = (videoId) => {
    setSelectedVideoId(videoId);
    setActiveTab("chat");
    setErrorMessage("");
    setNoticeMessage("");
  };

  const handleProcess = async () => {
    if (!file && !url.trim()) {
      alert("Please choose a local video/audio file or enter a YouTube URL.");
      return;
    }

    try {
      setUploading(true);
      setErrorMessage("");
      setNoticeMessage("");

      const response = await ProcessInput(file, url);
      const updatedVideos = await loadVideos();

      // Find the newly indexed video by id or title
      const matchedVid =
        updatedVideos.find((v) => v.video_id === response?.video_id) ||
        updatedVideos.find((v) => v.title === response?.title) ||
        null;

      if (matchedVid) {
        setSelectedVideoId(matchedVid.video_id);
        setActiveTab("chat");
      }

      if (response?.already_indexed) {
        setNoticeMessage("⚡ This video was already indexed in Qdrant! Switched to its dedicated chat panel.");
      } else {
        setNoticeMessage(`✅ Transcribed & indexed "${response?.title || 'Video'}" in Qdrant!`);
      }

      setFile(null);
      setUrl("");
    } catch (error) {
      console.error("Processing failed:", error);
      setErrorMessage(error.message || "Failed to process video.");
    } finally {
      setUploading(false);
    }
  };

  const handleAsk = async (e) => {
    if (e) e.preventDefault();
    if (!question.trim()) return;
    if (!selectedVideoId) {
      setErrorMessage("Please select a video from the library first.");
      return;
    }

    const currentQ = question.trim();
    const userMsgId = Date.now().toString();

    // Add user question to this video's chat
    setChatHistory((prev) => ({
      ...prev,
      [selectedVideoId]: [
        ...(prev[selectedVideoId] || []),
        { id: userMsgId, sender: "user", text: currentQ }
      ]
    }));

    setQuestion("");
    setAsking(true);
    setErrorMessage("");

    try {
      // Send query strictly scoped to this video_id
      const data = await askQuestion(currentQ, selectedVideoId);

      const assistantMsgId = (Date.now() + 1).toString();
      setChatHistory((prev) => ({
        ...prev,
        [selectedVideoId]: [
          ...(prev[selectedVideoId] || []),
          {
            id: assistantMsgId,
            sender: "assistant",
            text: data.answer,
            timestamp: data.timestamp,
            video_title: data.video_title,
            segments: data.segments || []
          }
        ]
      }));
    } catch (error) {
      console.error("Error getting answer:", error);
      setQuestion(currentQ);
      setErrorMessage(error.message || "Error generating response.");
    } finally {
      setAsking(false);
    }
  };

  const currentMessages = (selectedVideoId && chatHistory[selectedVideoId]) || [];

  const toggleSegments = (msgId) => {
    setOpenSegments((prev) => ({ ...prev, [msgId]: !prev[msgId] }));
  };

  return (
    <div className="flex h-screen bg-slate-950 text-slate-100 font-sans overflow-hidden">
      {/* --- SIDEBAR: VIDEO LIBRARY --- */}
      <aside className="w-80 bg-slate-900/90 border-r border-slate-800 flex flex-col backdrop-blur-xl">
        {/* Brand Header */}
        <div className="p-5 border-b border-slate-800/80">
          <div className="flex items-center justify-between">
            <h1 className="text-xl font-black tracking-tight bg-clip-text text-transparent bg-gradient-to-r from-blue-400 via-indigo-300 to-purple-400 flex items-center gap-2">
              <span>🎬</span> TranscriptRAG
            </h1>
            <span className="text-[10px] uppercase font-bold bg-indigo-500/20 text-indigo-300 px-2 py-0.5 rounded-full border border-indigo-500/30">
              Qdrant Cloud
            </span>
          </div>
          <p className="text-slate-400 text-xs mt-1">Video Semantic Search &amp; Grounding</p>
        </div>

        {/* Action: Add New Video */}
        <div className="p-3">
          <button
            onClick={() => {
              setActiveTab("upload");
              setErrorMessage("");
              setNoticeMessage("");
            }}
            className={`w-full py-2.5 px-4 rounded-xl text-sm font-semibold flex items-center justify-center gap-2 transition shadow-sm ${
              activeTab === "upload"
                ? "bg-indigo-600 text-white shadow-indigo-600/30"
                : "bg-slate-800/80 hover:bg-slate-800 text-slate-200 border border-slate-700/60"
            }`}
          >
            <span>➕</span>
            <span>Index New Video / Audio</span>
          </button>
        </div>

        {/* Video List Header */}
        <div className="px-4 py-2 flex items-center justify-between text-xs font-semibold uppercase tracking-wider text-slate-400">
          <span>Indexed Videos ({videos.length})</span>
          <button
            onClick={loadVideos}
            title="Refresh library"
            className="hover:text-indigo-400 transition"
          >
            🔄
          </button>
        </div>

        {/* Video Items Scrollable List */}
        <div className="flex-1 overflow-y-auto px-3 space-y-2 pb-4">
          {videos.length === 0 ? (
            <div className="text-center py-12 px-4 text-slate-500 text-xs">
              <p className="text-2xl mb-2">📼</p>
              No videos indexed yet.<br />Click "+ Index New Video" above to get started!
            </div>
          ) : (
            videos.map((vid) => {
              const isSelected = selectedVideoId === vid.video_id && activeTab === "chat";
              const isYouTube = vid.video_id?.startsWith("youtube_");

              return (
                <div
                  key={vid.video_id}
                  onClick={() => handleSelectVideo(vid.video_id)}
                  className={`group p-3.5 rounded-2xl cursor-pointer transition border relative ${
                    isSelected
                      ? "bg-indigo-600/15 border-indigo-500/60 shadow-md shadow-indigo-500/10"
                      : "bg-slate-900/40 hover:bg-slate-800/60 border-slate-800/80 hover:border-slate-700"
                  }`}
                >
                  <div className="flex items-start gap-2.5">
                    <span className="text-lg mt-0.5">{isYouTube ? "📺" : "🎵"}</span>
                    <div className="flex-1 min-w-0">
                      <h3
                        className={`text-xs font-semibold truncate ${
                          isSelected ? "text-indigo-300" : "text-slate-200 group-hover:text-slate-100"
                        }`}
                        title={vid.title}
                      >
                        {vid.title}
                      </h3>
                      <div className="flex items-center gap-2 mt-1.5 text-[10px] text-slate-400">
                        <span className="bg-slate-800 px-1.5 py-0.5 rounded font-mono">
                          ⏱ {formatSeconds(vid.duration_seconds)}
                        </span>
                        <span>•</span>
                        <span>{vid.chunks_count} chunks</span>
                      </div>
                    </div>
                  </div>

                  {isSelected && (
                    <span className="absolute right-3 top-3.5 h-2 w-2 rounded-full bg-indigo-400 shadow-sm shadow-indigo-400"></span>
                  )}
                </div>
              );
            })
          )}
        </div>
      </aside>

      {/* --- MAIN WORKSPACE --- */}
      <main className="flex-1 flex flex-col overflow-hidden bg-gradient-to-br from-slate-950 via-slate-900 to-indigo-950/40">
        {/* TOP STATUS BANNERS */}
        {errorMessage && (
          <div className="m-4 mb-0 p-3.5 rounded-xl bg-red-500/10 border border-red-500/30 text-red-300 text-xs flex items-center justify-between">
            <div className="flex items-center gap-2">
              <span>⚠️</span>
              <span>{errorMessage}</span>
            </div>
            <button onClick={() => setErrorMessage("")} className="font-bold text-red-400 hover:text-red-200">
              ✕
            </button>
          </div>
        )}

        {noticeMessage && (
          <div className="m-4 mb-0 p-3.5 rounded-xl bg-indigo-500/15 border border-indigo-500/30 text-indigo-200 text-xs flex items-center justify-between">
            <div className="flex items-center gap-2">
              <span>ℹ️</span>
              <span>{noticeMessage}</span>
            </div>
            <button onClick={() => setNoticeMessage("")} className="font-bold text-indigo-400 hover:text-indigo-200">
              ✕
            </button>
          </div>
        )}

        {/* --- VIEW 1: DEDICATED CHAT PANEL (PER VIDEO) --- */}
        {activeTab === "chat" && selectedVideo && (
          <div className="flex-1 flex flex-col overflow-hidden">
            {/* Active Video Header */}
            <header className="p-4 border-b border-slate-800/80 bg-slate-900/60 backdrop-blur-md flex items-center justify-between">
              <div className="flex items-center gap-3 min-w-0">
                <span className="text-2xl">{selectedVideo.video_id?.startsWith("youtube_") ? "📺" : "🎵"}</span>
                <div className="min-w-0">
                  <h2 className="text-sm font-bold text-slate-100 truncate" title={selectedVideo.title}>
                    {selectedVideo.title}
                  </h2>
                  <div className="flex items-center gap-2 text-xs text-indigo-400">
                    <span className="inline-block w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse"></span>
                    <span>Queries strictly scoped to this video in Qdrant</span>
                    <span className="text-slate-500">•</span>
                    <span className="font-mono text-slate-400">{formatSeconds(selectedVideo.duration_seconds)}</span>
                  </div>
                </div>
              </div>

              <div className="flex items-center gap-2">
                <button
                  onClick={() => {
                    setChatHistory((prev) => ({ ...prev, [selectedVideo.video_id]: [] }));
                  }}
                  className="text-xs bg-slate-800 hover:bg-slate-700 text-slate-300 px-3 py-1.5 rounded-lg border border-slate-700/60 transition"
                  title="Clear conversation for this video"
                >
                  Clear Chat
                </button>
              </div>
            </header>

            {/* Conversation Messages */}
            <div className="flex-1 overflow-y-auto p-6 space-y-6">
              {currentMessages.length === 0 ? (
                <div className="h-full flex flex-col items-center justify-center text-center text-slate-400 max-w-md mx-auto">
                  <div className="p-4 rounded-3xl bg-indigo-500/10 border border-indigo-500/20 text-3xl mb-4">
                    💬
                  </div>
                  <h3 className="text-base font-bold text-slate-200">
                    Chat Panel for "{selectedVideo.title}"
                  </h3>
                  <p className="text-xs text-slate-400 mt-2 leading-relaxed">
                    Ask any question regarding this video. The AI will retrieve the most relevant transcript excerpts, provide the <strong className="text-indigo-300">exact timestamps</strong>, and summarize <strong className="text-indigo-300">what is being taught</strong>.
                  </p>

                  <div className="mt-6 flex flex-wrap gap-2 justify-center">
                    {["What is being taught in this video?", "Give me a summary of key points", "Where are the main concepts introduced?"].map((suggestion, i) => (
                      <button
                        key={i}
                        onClick={() => {
                          setQuestion(suggestion);
                        }}
                        className="text-xs bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-300 px-3 py-1.5 rounded-full transition"
                      >
                        "{suggestion}"
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                currentMessages.map((msg) => (
                  <div
                    key={msg.id}
                    className={`flex ${msg.sender === "user" ? "justify-end" : "justify-start"}`}
                  >
                    {msg.sender === "user" ? (
                      <div className="max-w-lg bg-indigo-600 text-white p-4 rounded-2xl rounded-tr-sm shadow-md text-sm leading-relaxed">
                        {msg.text}
                      </div>
                    ) : (
                      <div className="max-w-2xl bg-slate-900/90 border border-slate-800 p-5 rounded-2xl rounded-tl-sm shadow-xl space-y-3.5">
                        {/* Discussion Timestamps Badge */}
                        <div className="flex items-center justify-between border-b border-slate-800 pb-2.5">
                          <div className="flex items-center gap-1.5 text-xs font-semibold text-indigo-400 uppercase tracking-wider">
                            <span>📍</span>
                            <span>Exact Discussion Timestamps</span>
                          </div>
                          <div className="bg-indigo-950/90 border border-indigo-700/60 px-2.5 py-0.5 rounded-full font-mono text-xs font-bold text-indigo-200">
                            ⏱ {msg.timestamp || "Video Segment"}
                          </div>
                        </div>

                        {/* What is Being Taught */}
                        <div className="text-slate-200 text-sm leading-relaxed whitespace-pre-line bg-slate-800/40 p-3.5 rounded-xl border border-slate-800/60">
                          {msg.text}
                        </div>

                        {/* Expandable Segments */}
                        {msg.segments && msg.segments.length > 0 && (
                          <div className="pt-1">
                            <button
                              onClick={() => toggleSegments(msg.id)}
                              className="text-xs text-indigo-400 hover:text-indigo-300 font-medium flex items-center gap-1 transition"
                            >
                              <span>{openSegments[msg.id] ? "▼ Hide" : "▶ Show"} Relevant Transcript Excerpts ({msg.segments.length})</span>
                            </button>

                            {openSegments[msg.id] && (
                              <div className="mt-2.5 space-y-2 max-h-48 overflow-y-auto pr-1">
                                {msg.segments.map((seg, idx) => (
                                  <div
                                    key={idx}
                                    className="bg-slate-950/80 border border-slate-800 p-3 rounded-xl text-xs space-y-1"
                                  >
                                    <div className="flex items-center justify-between text-indigo-300 font-mono text-[11px]">
                                      <span>⏱ {seg.start_formatted} - {seg.end_formatted}</span>
                                      {seg.score != null && (
                                        <span className="text-slate-500 font-sans text-[10px]">
                                          Similarity: {(seg.score * 100).toFixed(1)}%
                                        </span>
                                      )}
                                    </div>
                                    <p className="text-slate-300 italic">"{seg.text}"</p>
                                  </div>
                                ))}
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                ))
              )}

              {asking && (
                <div className="flex justify-start">
                  <div className="bg-slate-900/90 border border-slate-800 p-4 rounded-2xl rounded-tl-sm text-xs text-indigo-300 flex items-center gap-3">
                    <svg className="animate-spin h-4 w-4 text-indigo-400" fill="none" viewBox="0 0 24 24">
                      <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"></circle>
                      <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8H4z"></path>
                    </svg>
                    <span>Extracting exact timestamps and generating grounded summary...</span>
                  </div>
                </div>
              )}
              <div ref={chatEndRef} />
            </div>

            {/* Bottom Question Input Bar */}
            <form onSubmit={handleAsk} className="p-4 bg-slate-900/80 border-t border-slate-800 flex gap-3">
              <input
                type="text"
                placeholder={`Ask a question about "${selectedVideo.title}"...`}
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                disabled={asking}
                className="flex-1 bg-slate-950 border border-slate-700/80 rounded-xl px-4 py-3 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:border-transparent transition"
              />
              <button
                type="submit"
                disabled={asking || !question.trim()}
                className="bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white font-semibold px-6 py-3 rounded-xl transition flex items-center gap-2 shadow-lg shadow-indigo-600/25 cursor-pointer disabled:cursor-not-allowed"
              >
                <span>Ask</span>
                <span>➤</span>
              </button>
            </form>
          </div>
        )}

        {/* --- VIEW 2: UPLOAD & INDEX PANEL --- */}
        {activeTab === "upload" && (
          <div className="flex-1 flex flex-col items-center justify-center p-6 overflow-y-auto">
            <div className="bg-slate-900/90 border border-slate-800 p-8 rounded-3xl shadow-2xl w-full max-w-lg space-y-6">
              <div className="text-center">
                <div className="inline-block p-3 rounded-2xl bg-indigo-500/10 border border-indigo-500/20 text-3xl mb-3">
                  📥
                </div>
                <h2 className="text-2xl font-bold text-slate-100">Index New Video or Audio</h2>
                <p className="text-xs text-slate-400 mt-1">
                  Upload local media or paste a YouTube URL. Chunks will be stored in Qdrant with deduplication.
                </p>
              </div>

              {/* Local File Option */}
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400 mb-2">
                  Option 1: Upload Local Video / Audio File
                </label>
                <input
                  type="file"
                  accept="video/*,audio/*,.mp4,.mkv,.avi,.mov,.webm,.mpeg,.mpg,.m4v,.flv,.3gp,.mp3,.wav,.m4a,.aac,.flac,.ogg"
                  onChange={(e) => {
                    setFile(e.target.files[0] || null);
                    if (e.target.files[0]) setUrl("");
                  }}
                  className="w-full text-xs text-slate-300 file:mr-3 file:py-2.5 file:px-4 file:rounded-xl file:border-0 file:text-xs file:font-semibold file:bg-indigo-600 file:text-white hover:file:bg-indigo-500 file:cursor-pointer transition bg-slate-950 p-2.5 rounded-xl border border-slate-800"
                />
              </div>

              <div className="flex items-center">
                <div className="flex-1 border-t border-slate-800"></div>
                <span className="px-3 text-[10px] uppercase font-bold text-slate-500">OR</span>
                <div className="flex-1 border-t border-slate-800"></div>
              </div>

              {/* YouTube URL Option */}
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400 mb-2">
                  Option 2: YouTube URL
                </label>
                <input
                  type="text"
                  placeholder="https://www.youtube.com/watch?v=..."
                  value={url}
                  onChange={(e) => {
                    setUrl(e.target.value);
                    if (e.target.value) setFile(null);
                  }}
                  className="w-full p-3 bg-slate-950 border border-slate-800 rounded-xl text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:border-transparent transition"
                />
              </div>

              {/* Submit Button */}
              <button
                onClick={handleProcess}
                disabled={uploading || (!file && !url.trim())}
                className="w-full bg-gradient-to-r from-indigo-600 to-purple-600 hover:from-indigo-500 hover:to-purple-500 text-white py-3.5 rounded-xl text-sm font-semibold transition shadow-lg shadow-indigo-600/25 disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2"
              >
                {uploading ? (
                  <>
                    <svg className="animate-spin h-4 w-4 text-white" fill="none" viewBox="0 0 24 24">
                      <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"></circle>
                      <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8H4z"></path>
                    </svg>
                    <span>Transcribing &amp; Indexing to Qdrant...</span>
                  </>
                ) : (
                  <span>Process &amp; Open Chat Panel</span>
                )}
              </button>

              {videos.length > 0 && (
                <div className="text-center pt-2">
                  <button
                    onClick={() => setActiveTab("chat")}
                    className="text-xs text-slate-400 hover:text-slate-200 underline transition"
                  >
                    ← Back to Active Chat Panel
                  </button>
                </div>
              )}
            </div>
          </div>
        )}
      </main>
    </div>
  );
}

export default App;
