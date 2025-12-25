"""
clear_session.py
Script để clear session cũ và reset Redis state
"""
import sys
from cache.redis_manager import get_redis_storage
from datetime import datetime, timezone


def clear_session(force=False):
    """
    Clear session hiện tại trong Redis
    
    Args:
        force: Clear without confirmation
    """
    logger.info("=" * 70)
    logger.info("CLEAR SESSION TOOL")
    logger.info("=" * 70)
    
    redis = get_redis_storage()
    
    # Get current session
    session_data = redis.get_session_state()
    
    if not session_data:
        logger.info("\n✓ No active session found")
        return True
    
    # Show current session info
    logger.info("\nCurrent Session:")
    logger.info(f"  Session ID: {session_data.get('session_id')}")
    logger.info(f"  State: {session_data.get('state')}")
    logger.info(f"  Start Time: {session_data.get('start_time')}")
    logger.info(f"  Processed Count: {redis.get_processed_count()}")
    logger.info(f"  Pending Count: {redis.get_pending_count()}")
    logger.error(f"  Failed Count: {redis.get_failed_count()}")
    
    # Confirm
    if not force:
        logger.info("\n⚠ This will:")
        logger.info("  - Terminate current session")
        logger.info("  - Save to history")
        logger.info("  - Clear session state")
        logger.info("\nNote: Processed email IDs will be kept (with TTL)")
        
        response = input("\nDo you want to continue? (yes/no): ")
        if response.lower() not in ['yes', 'y']:
            logger.info("\n✗ Cancelled")
            return False
    
    # Clear session
    logger.info("\n⚙ Clearing session...")
    
    # Update state to terminated
    redis.update_session_field("state", "terminated")
    redis.update_session_field("end_time", datetime.now(timezone.utc).isoformat())
    redis.update_session_field("termination_reason", "manual_clear")
    
    # Save to history
    final_state = redis.get_session_state()
    redis.save_session_history(final_state)
    logger.info("  ✓ Saved to history")
    
    # Delete current session
    redis.delete_session()
    logger.info("  ✓ Session cleared")
    
    logger.info("\n✓ Session cleared successfully")
    logger.info("=" * 70)
    return True


def show_session_info():
    """Show detailed session information"""
    logger.info("=" * 70)
    logger.info("SESSION INFORMATION")
    logger.info("=" * 70)
    
    redis = get_redis_storage()
    
    # Current session
    session_data = redis.get_session_state()
    
    if session_data:
        logger.info("\nCurrent Session:")
        for key, value in session_data.items():
            logger.info(f"  {key}: {value}")
    else:
        logger.info("\n✓ No active session")
    
    # Statistics
    logger.info("\nStatistics:")
    logger.info(f"  Processed Emails: {redis.get_processed_count()}")
    logger.info(f"  Pending Emails: {redis.get_pending_count()}")
    logger.error(f"  Failed Emails: {redis.get_failed_count()}")
    
    # Recent history
    logger.info("\nRecent Sessions:")
    history = redis.get_session_history(limit=5)
    if history:
        for i, session in enumerate(history, 1):
            logger.info(f"  {i}. {session.get('session_id')} - {session.get('state')}")
    else:
        logger.info("  No history found")
    
    logger.info("=" * 70)


def reset_all_data(confirm_phrase="RESET ALL"):
    """
    ⚠ DANGER: Reset tất cả data trong Redis
    Chỉ dùng cho development/testing
    """
    logger.info("=" * 70)
    logger.info("⚠ DANGER ZONE: RESET ALL DATA")
    logger.info("=" * 70)
    
    logger.info("\nThis will DELETE ALL data in Redis:")
    logger.info("  - All sessions (current + history)")
    logger.info("  - All processed email IDs")
    logger.error("  - All pending/failed emails")
    logger.info("  - All metrics and counters")
    logger.info("  - All locks and subscriptions")
    
    logger.info(f"\nType '{confirm_phrase}' to confirm:")
    response = input("> ")
    
    if response != confirm_phrase:
        logger.info("\n✗ Cancelled (phrase didn't match)")
        return False
    
    redis = get_redis_storage()
    logger.info("\n⚙ Deleting all data...")
    
    # Get all keys
    all_keys = redis.get_all_keys()
    logger.info(f"  Found {len(all_keys)} keys")
    
    # Delete
    redis.flush_all(confirm=True)
    
    logger.info("\n✓ All data deleted")
    logger.info("=" * 70)
    return True


def main():
    """Main CLI"""
    import argparse
import logging

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

    
    parser = argparse.ArgumentParser(
        description="Session management tool for Email Ingestion Microservice"
    )
    
    parser.add_argument(
        'action',
        choices=['clear', 'info', 'reset'],
        help='Action to perform'
    )
    
    parser.add_argument(
        '--force',
        action='store_true',
        help='Skip confirmation prompts'
    )
    
    args = parser.parse_args()
    
    if args.action == 'clear':
        clear_session(force=args.force)
    elif args.action == 'info':
        show_session_info()
    elif args.action == 'reset':
        if args.force:
            reset_all_data()
        else:
            logger.info("⚠ Use --force flag for reset (dangerous operation)")


if __name__ == "__main__":
    # If no args, show interactive menu
    if len(sys.argv) == 1:
        logger.info("=" * 70)
        logger.info("SESSION MANAGEMENT TOOL")
        logger.info("=" * 70)
        logger.info("\nChoose an action:")
        logger.info("  1. Show session info")
        logger.info("  2. Clear current session")
        logger.info("  3. Reset all data (⚠ DANGER)")
        logger.info("  0. Exit")
        
        choice = input("\nEnter choice: ")
        
        if choice == '1':
            show_session_info()
        elif choice == '2':
            clear_session()
        elif choice == '3':
            reset_all_data()
        elif choice == '0':
            logger.info("Goodbye!")
        else:
            logger.info("Please only choose from 0 to 3")
    else:
        main()