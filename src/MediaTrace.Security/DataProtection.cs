using System.Security.Cryptography;

namespace MediaTrace.Security;

public sealed class DataProtection
{
    private readonly byte[]? _entropy;
    private readonly string? _keyFilePath;

    public DataProtection(byte[]? entropy = null, string? keyFilePath = null)
    {
        _entropy = entropy;
        _keyFilePath = keyFilePath;
    }

    public async Task<byte[]> ProtectAsync(byte[] plaintext, string purpose)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(purpose);
        ArgumentNullException.ThrowIfNull(plaintext);

        if (_keyFilePath is not null)
            return await ProtectAesAsync(plaintext, purpose).ConfigureAwait(false);

        if (OperatingSystem.IsWindows())
        {
            byte[] ciphertext = ProtectedData.Protect(
                plaintext,
                _entropy,
                DataProtectionScope.CurrentUser);
            return ciphertext;
        }

        throw new PlatformNotSupportedException("DPAPI requires Windows or a keyFilePath for AES fallback.");
    }

    public async Task<byte[]> UnprotectAsync(byte[] ciphertext, string purpose)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(purpose);
        ArgumentNullException.ThrowIfNull(ciphertext);

        if (_keyFilePath is not null)
            return await UnprotectAesAsync(ciphertext, purpose).ConfigureAwait(false);

        if (OperatingSystem.IsWindows())
        {
            byte[] plaintext = ProtectedData.Unprotect(
                ciphertext,
                _entropy,
                DataProtectionScope.CurrentUser);
            return plaintext;
        }

        throw new PlatformNotSupportedException("DPAPI requires Windows or a keyFilePath for AES fallback.");
    }

    private async Task<byte[]> ProtectAesAsync(byte[] plaintext, string purpose)
    {
        byte[] key = await GetOrCreateKeyAsync().ConfigureAwait(false);
        using var aes = Aes.Create();
        aes.Key = key;
        aes.GenerateIV();

        byte[] ciphertextBuffer;
        using (var encryptor = aes.CreateEncryptor())
        using (var ms = new MemoryStream())
        {
            ms.Write(aes.IV, 0, aes.IV.Length);
            using (var cs = new CryptoStream(ms, encryptor, CryptoStreamMode.Write))
            {
                await cs.WriteAsync(plaintext).ConfigureAwait(false);
            }
            ciphertextBuffer = ms.ToArray();
        }

        byte[] purposeBytes = System.Text.Encoding.UTF8.GetBytes(purpose);
        byte[] purposeLength = BitConverter.GetBytes(purposeBytes.Length);

        byte[] result = new byte[4 + purposeBytes.Length + ciphertextBuffer.Length];
        Buffer.BlockCopy(purposeLength, 0, result, 0, 4);
        Buffer.BlockCopy(purposeBytes, 0, result, 4, purposeBytes.Length);
        Buffer.BlockCopy(ciphertextBuffer, 0, result, 4 + purposeBytes.Length, ciphertextBuffer.Length);

        return result;
    }

    private async Task<byte[]> UnprotectAesAsync(byte[] ciphertext, string purpose)
    {
        if (ciphertext.Length < 4)
            throw new CryptographicException("Ciphertext too short.");

        int purposeLength = BitConverter.ToInt32(ciphertext, 0);
        if (purposeLength < 0 || 4 + purposeLength > ciphertext.Length)
            throw new CryptographicException("Invalid envelope format.");

        string storedPurpose = System.Text.Encoding.UTF8.GetString(ciphertext, 4, purposeLength);
        if (!string.Equals(storedPurpose, purpose, StringComparison.Ordinal))
            throw new CryptographicException("Purpose mismatch.");

        byte[] encrypted = new byte[ciphertext.Length - 4 - purposeLength];
        Buffer.BlockCopy(ciphertext, 4 + purposeLength, encrypted, 0, encrypted.Length);

        byte[] key = await GetOrCreateKeyAsync().ConfigureAwait(false);
        if (encrypted.Length < 16)
            throw new CryptographicException("Encrypted data too short.");

        byte[] iv = new byte[16];
        Buffer.BlockCopy(encrypted, 0, iv, 0, 16);

        byte[] payload = new byte[encrypted.Length - 16];
        Buffer.BlockCopy(encrypted, 16, payload, 0, payload.Length);

        using var aes = Aes.Create();
        aes.Key = key;
        aes.IV = iv;

        using var decryptor = aes.CreateDecryptor();
        using var ms = new MemoryStream(payload);
        using var cs = new CryptoStream(ms, decryptor, CryptoStreamMode.Read);
        using var resultMs = new MemoryStream();
        await cs.CopyToAsync(resultMs).ConfigureAwait(false);
        return resultMs.ToArray();
    }

    private async Task<byte[]> GetOrCreateKeyAsync()
    {
        if (_keyFilePath is null)
            throw new InvalidOperationException(
                "File-based key requires keyFilePath on non-Windows platforms.");

        if (File.Exists(_keyFilePath))
        {
            return await File.ReadAllBytesAsync(_keyFilePath).ConfigureAwait(false);
        }

        byte[] key = new byte[32];
        RandomNumberGenerator.Fill(key);

        string? dir = Path.GetDirectoryName(_keyFilePath);
        if (dir is not null)
            Directory.CreateDirectory(dir);

        await File.WriteAllBytesAsync(_keyFilePath, key).ConfigureAwait(false);
        return key;
    }
}
