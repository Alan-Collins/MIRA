To kill the backend:

`pkill -f 'uvicorn aibil.server'`

To kill the frontend:

`pkill -f 'vite'`

To kill both at once:

`pkill -f 'uvicorn aibil.server'; pkill -f 'vite'`

If you want to verify what's running first:

`pgrep -a -f 'uvicorn aibil.server'; pgrep -a -f 'vite'`

If you want to wipe the database, remove the file

`rm /home/alan/AIBiL_learn/backend/aibil.sqlite`
