"""Automatic indexing of files in rag_index_folder/ with duplicate checking."""

import os
import sys
import argparse
from pathlib import Path
from typing import List, Any
import codecs

# Add project root to path for agent_sim import
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from agent_sim.rag.manager import RAGManager

# Set UTF-8 encoding for stdout
if sys.stdout.encoding != 'utf-8':
    sys.stdout = codecs.getwriter('utf-8')(sys.stdout.buffer, 'strict')


# Supported file extensions
SUPPORTED_EXTENSIONS = {
    '.txt', '.py', '.js', '.ts', '.json', 
    '.yaml', '.yml', '.md', '.rst', '.html', 
    '.css', '.sh', '.bat', '.ps1'
}

def is_file_indexed(file_path: str, rag_manager: RAGManager) -> bool:
    """Check if a document with the same source already exists in vector DB."""
    try:
        docs = rag_manager.list_documents()
        
        for doc in docs:
            if 'source' in doc and doc['source'] == file_path:
                return True
        
        return False
    except Exception as e:
        print("  WARNING: Error checking duplicate")
        return False


def auto_index_folder(folder_path: str, 
                      embed_model: str = None, 
                      chunk_size: int = None, 
                      chunk_overlap: int = None) -> dict:
    """
    Automatically index all files in the folder.
    
    Returns:
        Indexing statistics
    """
    folder = Path(folder_path)
    
    if not folder.exists():
        print("ERROR: Folder not found")
        return {"error": "Folder does not exist"}
    
    # Find all supported files (recursively)
    files_to_index = []
    for ext in SUPPORTED_EXTENSIONS:
        files_to_index.extend(folder.rglob(f"*{ext}"))
    
    if not files_to_index:
        print("WARNING: Files found to index: 0")
        return {"files_found": 0, "indexed": 0, "skipped": 0}
    
    print("Found {} files for indexing".format(len(files_to_index)))
    print("Folder: {}".format(folder_path))
    
    # Create RAG Manager (without config object)
    rag_manager = RAGManager(
        embed_model=embed_model,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap
    )
    
    indexed_count = 0
    skipped_count = 0
    errors = []
    
    for file_path in files_to_index:
        abs_path = str(file_path.resolve())
        
        # Duplicate check
        if is_file_indexed(abs_path, rag_manager):
            print("SKIPPED (already exists): {}".format(file_path.name))
            skipped_count += 1
            continue
        
        try:
            result = rag_manager.ingest(abs_path)
            
            # Check success by looking for doc_id or error key
            if 'doc_id' in result and 'error' not in result:
                chunks = result.get('chunk_count', result.get('chunks', 0))
                print("ADDED: {} ({} chunks)".format(file_path.name, chunks))
                indexed_count += 1
            else:
                error_msg = result.get('error', 'Unknown error')
                errors.append("{}: {}".format(file_path.name, error_msg))
        except Exception as e:
            import traceback
            print("  EXCEPTION for {}: {}".format(file_path.name, str(e)))
            traceback.print_exc()
            errors.append("{}: {}".format(file_path.name, str(e)))
    
    # Save statistics
    print("\nRESULTS:")
    print("  Files added: {}".format(indexed_count))
    print("  Skipped (duplicates): {}".format(skipped_count))
    print("  Errors: {}".format(len(errors)))
    
    if errors:
        print("\nErrors:")
        for error in errors:
            print("  - {}".format(error))
    
    return {
        "files_found": len(files_to_index),
        "indexed": indexed_count,
        "skipped": skipped_count,
        "errors": errors
    }


def test_rag_search(query: str, rag_manager: RAGManager, k: int = 2) -> dict:
    """Test RAG search functionality."""
    try:
        results = rag_manager.search(query, k=k)
        
        if results:
            print("\n[SEARCH TEST] query: {}".format(query))
            for i, chunk in enumerate(results[:k], 1):
                preview = chunk[:200] + "..." if len(chunk) > 200 else chunk
                print("  [{}] {}".format(i, preview))
            return {"found": len(results), "results": results}
        else:
            print("\n[SEARCH TEST] query: '{}' -> No results found".format(query))
            return {"found": 0, "results": []}
    except Exception as e:
        print("\n[SEARCH ERROR]: {}".format(e))
        import traceback
        traceback.print_exc()
        return {"error": str(e)}


def main():
    parser = argparse.ArgumentParser(description="Automatic file indexing in folder")
    parser.add_argument('-f', '--folder', 
                        default='rag_index_folder/',
                        help='Path to documents folder (default: rag_index_folder/)')
    parser.add_argument('-m', '--embed-model',
                        help='Embedding model (e.g., qwen3-embedding:4b)')
    parser.add_argument('-s', '--chunk-size', type=int, default=None,
                        help='Chunk size in characters')
    parser.add_argument('-o', '--chunk-overlap', type=int, default=None,
                        help='Overlap between chunks')
    parser.add_argument('--test-query', dest='test_queries', action='append', default=[],
                        help='A query to try after indexing (with --test-search); may be given more than once')
    parser.add_argument('--test-search', action='store_true',
                        help='Test RAG search after indexing')
    
    args = parser.parse_args()
    
    print("Script dir: {}".format(Path(__file__).parent))
    print("Project root: {}".format(project_root))
    print("sys.path[0]: {}".format(sys.path[0]))
    
    try:
        stats = auto_index_folder(
            folder_path=args.folder,
            embed_model=args.embed_model,
            chunk_size=args.chunk_size,
            chunk_overlap=args.chunk_overlap
        )
        
        # Test RAG search if requested
        if args.test_search:
            rag_manager = RAGManager(
                embed_model=args.embed_model,
                chunk_size=args.chunk_size,
                chunk_overlap=args.chunk_overlap
            )
            for query in args.test_queries:
                test_rag_search(query, rag_manager)
        
        sys.exit(1 if stats.get('errors') else 0)
    except Exception as e:
        print("\nCRITICAL ERROR: {}".format(e))
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
