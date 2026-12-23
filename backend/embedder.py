# embedder.py — all-MiniLM-L6-v2 on ONNX Runtime. Used for the index and for queries.
#
# Chroma's own embedding function, with two changes: the model folder can be
# set, so the Docker image can ship it, and it runs with little memory.

from pathlib import Path

from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2

from . import config


class Embedder(ONNXMiniLM_L6_V2):
    if config.EMBED_MODEL_DIR:
        DOWNLOAD_PATH = Path(config.EMBED_MODEL_DIR)
    _session = None

    @property
    def model(self):
        if self._session is None:
            options = self.ort.SessionOptions()
            options.log_severity_level = 3
            # The host has a fraction of a CPU, and the arena keeps memory it no longer needs.
            options.intra_op_num_threads = options.inter_op_num_threads = 1
            options.enable_cpu_mem_arena = False
            self._session = self.ort.InferenceSession(
                str(self.DOWNLOAD_PATH / self.EXTRACTED_FOLDER_NAME / "model.onnx"),
                providers=["CPUExecutionProvider"], sess_options=options)
        return self._session

    def embed(self, text: str) -> list[float]:
        """One text to one vector. Text beyond 256 tokens is cut off."""
        return self([text])[0].tolist()
