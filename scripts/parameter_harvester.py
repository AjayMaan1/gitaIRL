"""
Wrapper for the Zerodha Parameter Harvester.
This script allows running the harvester from the project root.
"""
import os
import sys

# Add the zerodha_system directory to the path
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ZITS_DIR = os.path.join(ROOT_DIR, "zerodha_system")
sys.path.append(ZITS_DIR)

if __name__ == "__main__":
    from scripts.parameter_harvester import run_parameter_harvest
    import argparse
    import logging

    parser = argparse.ArgumentParser(description="Weekly WMA Parameter Harvester (ZITS)")
    parser.add_argument("--limit", type=int, help="Limit number of symbols to process (for testing)")
    parser.add_argument("--batch-size", type=int, default=50, help="Batch size for parallel processing")
    parser.add_argument("--workers", type=int, default=4, help="Max workers for ThreadPoolExecutor")
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging")
    
    args = parser.parse_args()
    
    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(level=log_level, format="%(asctime)s - %(levelname)s - %(message)s")
    
    # Run the harvest
    run_parameter_harvest(limit=args.limit, batch_size=args.batch_size, max_workers=args.workers)
