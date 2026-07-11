using System.Security.Cryptography;
using Microsoft.VisualStudio.TestTools.UnitTesting;
using MediaTrace.Domain.ValueObjects;

namespace MediaTrace.Security.Tests;

[TestClass]
public sealed class DataProtectionTests
{
    [TestMethod]
    public async Task ProtectAsync_UnprotectAsync_RoundTrip()
    {
        string keyPath = Path.Combine(Path.GetTempPath(), $"mt_test_key_{Guid.NewGuid():N}.bin");
        try
        {
            var dp = new DataProtection(keyFilePath: keyPath);
            byte[] plaintext = System.Text.Encoding.UTF8.GetBytes("hello world");

            byte[] ciphertext = await dp.ProtectAsync(plaintext, "test-purpose");
            byte[] decrypted = await dp.UnprotectAsync(ciphertext, "test-purpose");

            CollectionAssert.AreEqual(plaintext, decrypted);
        }
        finally
        {
            if (File.Exists(keyPath))
                File.Delete(keyPath);
        }
    }

    [TestMethod]
    public async Task UnprotectAsync_WrongPurpose_ThrowsCryptographicException()
    {
        string keyPath = Path.Combine(Path.GetTempPath(), $"mt_test_key_{Guid.NewGuid():N}.bin");
        try
        {
            var dp = new DataProtection(keyFilePath: keyPath);
            byte[] plaintext = System.Text.Encoding.UTF8.GetBytes("secret");

            byte[] ciphertext = await dp.ProtectAsync(plaintext, "correct-purpose");

            await Assert.ThrowsExactlyAsync<CryptographicException>(
                () => dp.UnprotectAsync(ciphertext, "wrong-purpose"));
        }
        finally
        {
            if (File.Exists(keyPath))
                File.Delete(keyPath);
        }
    }

    [TestMethod]
    public async Task ProtectAsync_EmptyPlaintext_Succeeds()
    {
        string keyPath = Path.Combine(Path.GetTempPath(), $"mt_test_key_{Guid.NewGuid():N}.bin");
        try
        {
            var dp = new DataProtection(keyFilePath: keyPath);
            byte[] plaintext = [];

            byte[] ciphertext = await dp.ProtectAsync(plaintext, "purpose");
            byte[] decrypted = await dp.UnprotectAsync(ciphertext, "purpose");

            CollectionAssert.AreEqual(plaintext, decrypted);
        }
        finally
        {
            if (File.Exists(keyPath))
                File.Delete(keyPath);
        }
    }

    // The tests above all pass keyFilePath, which forces DataProtection onto its AES
    // fallback path - they never exercise the real ProtectedData.Protect/Unprotect(
    // ..., DataProtectionScope.CurrentUser) call that 09-storage-security-privacy.md
    // section 4/12 actually documents ("DPAPI same-user success/different-user failure
    // test"). These do, by constructing with no keyFilePath.

    [TestMethod]
    public async Task ProtectAsync_UnprotectAsync_RoundTrip_RealDpapi_SameUser()
    {
        var dp = new DataProtection();
        byte[] plaintext = System.Text.Encoding.UTF8.GetBytes("mediatrace-dpapi-same-user");

        byte[] ciphertext = await dp.ProtectAsync(plaintext, "test-purpose");
        byte[] decrypted = await dp.UnprotectAsync(ciphertext, "test-purpose");

        CollectionAssert.AreEqual(plaintext, decrypted);
    }

    /// <summary>
    /// A real different-Windows-user test needs a second account CI does not have. The
    /// CI-safe proxy DPAPI itself makes available: corrupt the protected bytes exactly
    /// as a foreign decryption context would (DPAPI ties the blob to the protecting
    /// user's master key - neither a different user nor tampered bytes can produce
    /// valid plaintext) and assert Unprotect fails closed with CryptographicException
    /// rather than returning garbage silently.
    /// </summary>
    [TestMethod]
    public async Task UnprotectAsync_TamperedCiphertext_RealDpapi_ThrowsCryptographicException()
    {
        var dp = new DataProtection();
        byte[] plaintext = System.Text.Encoding.UTF8.GetBytes("mediatrace-dpapi-tamper-check");
        byte[] ciphertext = await dp.ProtectAsync(plaintext, "test-purpose");

        byte[] tampered = (byte[])ciphertext.Clone();
        tampered[^1] ^= 0xFF;

        await Assert.ThrowsExactlyAsync<CryptographicException>(
            () => dp.UnprotectAsync(tampered, "test-purpose"));
    }

    /// <summary>
    /// Entropy is this codebase's per-install secret (09-storage-security-privacy.md
    /// section 4: "per-install random optional entropy stored under a current-user
    /// ACL"). A blob protected under one install's entropy failing to unprotect under
    /// another is the same-user, different-install analogue of the cross-user case,
    /// and unlike a second Windows account it is fully reproducible in CI.
    /// </summary>
    [TestMethod]
    public async Task UnprotectAsync_DifferentEntropy_RealDpapi_ThrowsCryptographicException()
    {
        byte[] entropyA = System.Text.Encoding.UTF8.GetBytes("install-a-entropy-000000000000");
        byte[] entropyB = System.Text.Encoding.UTF8.GetBytes("install-b-entropy-111111111111");
        var dpA = new DataProtection(entropy: entropyA);
        var dpB = new DataProtection(entropy: entropyB);
        byte[] plaintext = System.Text.Encoding.UTF8.GetBytes("mediatrace-dpapi-entropy-check");

        byte[] ciphertext = await dpA.ProtectAsync(plaintext, "test-purpose");

        await Assert.ThrowsExactlyAsync<CryptographicException>(
            () => dpB.UnprotectAsync(ciphertext, "test-purpose"));
    }
}

[TestClass]
public sealed class SecretStoreTests
{
    [TestMethod]
    public void StoreSecret_RetrieveSecret_ReturnsCopy()
    {
        var store = new SecretStore();
        byte[] secret = [1, 2, 3, 4];

        string leaseId = store.StoreSecret(secret, TimeSpan.FromMinutes(5));

        byte[]? retrieved = store.RetrieveSecret(leaseId);
        Assert.IsNotNull(retrieved);
        CollectionAssert.AreEqual(secret, retrieved);
    }

    [TestMethod]
    public void RetrieveSecret_Expired_ReturnsNull()
    {
        var store = new SecretStore();
        byte[] secret = [10, 20, 30];

        string leaseId = store.StoreSecret(secret, TimeSpan.FromMilliseconds(1));

        Thread.Sleep(10);

        byte[]? retrieved = store.RetrieveSecret(leaseId);
        Assert.IsNull(retrieved);
    }

    [TestMethod]
    public void RetrieveSecret_NonExistent_ReturnsNull()
    {
        var store = new SecretStore();

        byte[]? retrieved = store.RetrieveSecret("non-existent-id");
        Assert.IsNull(retrieved);
    }

    [TestMethod]
    public void RevokeLease_RemovesSecret()
    {
        var store = new SecretStore();
        byte[] secret = [5, 6, 7];

        string leaseId = store.StoreSecret(secret, TimeSpan.FromMinutes(5));
        store.RevokeLease(leaseId);

        byte[]? retrieved = store.RetrieveSecret(leaseId);
        Assert.IsNull(retrieved);
    }

    [TestMethod]
    public void RevokeLease_NonExistent_DoesNotThrow()
    {
        var store = new SecretStore();
        store.RevokeLease("non-existent");
    }

    [TestMethod]
    public void RetrieveSecret_ReturnsClone_NotSameReference()
    {
        var store = new SecretStore();
        byte[] secret = [1, 2, 3];

        string leaseId = store.StoreSecret(secret, TimeSpan.FromMinutes(5));
        byte[]? first = store.RetrieveSecret(leaseId);
        byte[]? second = store.RetrieveSecret(leaseId);

        Assert.IsNotNull(first);
        Assert.IsNotNull(second);
        CollectionAssert.AreEqual(first, second);
        Assert.AreNotSame(first, second);
    }
}

[TestClass]
public sealed class PathSanitizerTests
{
    [TestMethod]
    public void SanitizeFileName_NormalName_ReturnsSame()
    {
        SafeFileName result = PathSanitizer.SanitizeFileName("file.txt");
        Assert.AreEqual("file.txt", result.Value);
    }

    [TestMethod]
    public void SanitizeFileName_PathTraversal_Removed()
    {
        SafeFileName result = PathSanitizer.SanitizeFileName("../../../etc/passwd");
        Assert.IsFalse(result.Value.Contains(".."));
        Assert.IsFalse(result.Value.Contains('/'));
    }

    [TestMethod]
    public void SanitizeFileName_ReservedName_Prefixed()
    {
        SafeFileName result = PathSanitizer.SanitizeFileName("CON.txt");
        Assert.IsTrue(result.Value.StartsWith('_'));
    }

    [TestMethod]
    public void SanitizeFileName_IllegalChars_Replaced()
    {
        SafeFileName result = PathSanitizer.SanitizeFileName("file<>:\"|?*.txt");
        Assert.IsFalse(result.Value.Contains('<'));
        Assert.IsFalse(result.Value.Contains('>'));
        Assert.IsFalse(result.Value.Contains(':'));
    }

    [TestMethod]
    public void SanitizeFileName_DotDotOnly_ReturnsUnderscore()
    {
        SafeFileName result = PathSanitizer.SanitizeFileName("..");
        Assert.AreEqual("_", result.Value);
    }

    [TestMethod]
    public void IsSubPath_WithinBase_ReturnsTrue()
    {
        string baseDir = Path.Combine(Path.GetTempPath(), "testbase");
        string subPath = Path.Combine(baseDir, "sub", "file.txt");

        Assert.IsTrue(PathSanitizer.IsSubPath(subPath, baseDir));
    }

    [TestMethod]
    public void IsSubPath_OutsideBase_ReturnsFalse()
    {
        string baseDir = Path.Combine(Path.GetTempPath(), "testbase");
        string outsidePath = Path.Combine(Path.GetTempPath(), "other", "file.txt");

        Assert.IsFalse(PathSanitizer.IsSubPath(outsidePath, baseDir));
    }

    [TestMethod]
    public void ComputeSafePath_ValidRelative_ReturnsAbsolute()
    {
        string baseDir = Path.GetTempPath();
        string result = PathSanitizer.ComputeSafePath(baseDir, "sub/file.txt");

        Assert.IsTrue(Path.IsPathRooted(result));
        Assert.IsTrue(result.StartsWith(baseDir));
    }

    [TestMethod]
    public void ComputeSafePath_Traversal_Throws()
    {
        string baseDir = Path.Combine(Path.GetTempPath(), "testbase");

        Assert.ThrowsExactly<InvalidOperationException>(
            () => PathSanitizer.ComputeSafePath(baseDir, "../../etc/passwd"));
    }
}

[TestClass]
public sealed class ProcessTreeGuardTests
{
    [TestMethod]
    public void CreateAndDispose_DoesNotThrow()
    {
        var guard = new ProcessTreeGuard($"mt_test_job_{Guid.NewGuid():N}");
        guard.Dispose();
    }

    [TestMethod]
    public void AssignProcess_CurrentProcess_DoesNotThrow()
    {
        using var guard = new ProcessTreeGuard($"mt_test_job_{Guid.NewGuid():N}");
        guard.AssignProcess(Environment.ProcessId);
    }
}

[TestClass]
public sealed class BootstrapSmokeTests
{
    [TestMethod]
    public void ProjectLoads() => Assert.IsNotNull(GetType());
}
