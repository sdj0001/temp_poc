"""
Temporal worker: runs workflows and activities.
Run with: PYTHONPATH=temporal python -m autofabric.worker
"""
import asyncio
import os
from concurrent.futures import ThreadPoolExecutor

from temporalio.client import Client
from temporalio.worker import Worker

from autofabric.work import activities
from autofabric.workflows import ConfigurableStepWorkflow, FundPackageWorkflow


async def main() -> None:
    host = os.environ.get("TEMPORAL_HOST", "localhost")
    port = int(os.environ.get("TEMPORAL_PORT", "7233"))
    task_queue = os.environ.get("TEMPORAL_TASK_QUEUE", "autofabric-task-queue")

    client = await Client.connect(f"{host}:{port}")
    worker = Worker(
        client,
        task_queue=task_queue,
        workflows=[FundPackageWorkflow, ConfigurableStepWorkflow],
        activities=[
            activities.copy_directory,
            activities.excel_to_pdf,
            activities.execute_tool_activity,
            activities.list_excel_files,
            activities.read_excel_cell_b3,
            activities.rename_files_by_fund_name,
            activities.resume_tool_activity,
            activities.send_approval_notification,
            activities.transaction_summary_compute,
            activities.zip_folder,
        ],
        activity_executor=ThreadPoolExecutor(max_workers=8),
    )
    print(f"Worker listening on {host}:{port}, task_queue={task_queue}")
    await worker.run()


if __name__ == "__main__":
    asyncio.run(main())
