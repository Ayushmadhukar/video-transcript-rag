def merge_chunks(chunks, n: int = 5, overlap: int = 1):
    """
    Groups consecutive transcript segments into overlapping chunks so context
    across chunk boundaries is preserved.
    """
    if not chunks:
        return []
    if n <= 0:
        raise ValueError("Chunk size 'n' must be greater than 0.")

    overlap = max(0, min(overlap, n - 1))
    step = n - overlap
    new_chunks = []
    num_chunks = len(chunks)

    start_idx = 0
    while start_idx < num_chunks:
        end_idx = min(start_idx + n, num_chunks)
        group = chunks[start_idx:end_idx]

        new_chunks.append({
            "video_number": group[0]["video_number"],
            "title": group[0]["title"],
            "start": group[0]["start"],
            "end": group[-1]["end"],
            "text": " ".join(c["text"] for c in group)
        })

        if end_idx >= num_chunks:
            break
        start_idx += step

    return new_chunks
