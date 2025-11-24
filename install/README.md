# SVP Server Deployment

## Quick Setup

### 1. Prepare Environment (First time only)
```batch
cd handleVoiceVerification
python -m venv .venv
.venv\Scripts\activate
pip install pyinstaller
```

### 2. Build Server
```batch
install\build.bat
```

### 3. Install Windows Service (Optional)
Run as Administrator:
```batch
install\install_service.bat
```
The script will automatically download and install NSSM if not found.

## Usage

### Run Directly
```batch
dist\SVPVerificationServer.exe
```

### Service Commands
```batch
net start SVPVerificationServer
net stop SVPVerificationServer
```

### Uninstall Service
```batch
install\uninstall.bat
```

### Test Client
```batch
python voiceprint_client_svp.py --port 16666
```

## Files

- `build.bat` - Build executable from source
- `install_service.bat` - Install as Windows service (auto-installs NSSM)
- `install_nssm.bat` - NSSM auto-installer
- `uninstall.bat` - Uninstall Windows service
- `dist/SVPVerificationServer.exe` - Built executable
- `logs/service.log` - Service log file