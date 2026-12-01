"""RAG search tool for the agent."""
from langchain_core.tools import tool


def create_rag_search_tool(rag_manager, k: int = 4):
    """Create a LangChain tool that searches the RAG database."""

    @tool
    def rag_search(query: str) -> str:
        """Search the local knowledge base for relevant information.

        Use this when you need to find information from documents that were
        previously added to the RAG database. The query should be a natural
        language question or search phrase.

        Args:
            query: Search query or question.

        Returns:
            Relevant text chunks from the knowledge base, or a message if nothing found.
        """
        try:
            chunks = rag_manager.search(query, k=k)
            if not chunks:
                return "No relevant documents found in the knowledge base."
            return "\n\n---\n\n".join(chunks)
        except Exception as e:
            return f"RAG search error: {e}"

    return rag_search
