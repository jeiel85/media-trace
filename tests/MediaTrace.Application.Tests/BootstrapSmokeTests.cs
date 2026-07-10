using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace MediaTrace.Application.Tests;

[TestClass]
public sealed class BootstrapSmokeTests
{
    [TestMethod]
    public void ProjectLoads() => Assert.IsNotNull(GetType());
}
