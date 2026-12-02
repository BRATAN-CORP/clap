# frozen_string_literal: true

# Homebrew packaging draft for the published PyPI source archive.
# This file has not been submitted to Homebrew/homebrew-core.
class ClapCompiler < Formula
  include Language::Python::Virtualenv

  desc "Zero-setup C/C++ compiler frontend"
  homepage "https://github.com/BRATAN-CORP/clap"
  url "https://files.pythonhosted.org/packages/8a/36/05d66d688082f7b086e50f4e75e1e34837962e1314b3dfc025850c133949/clap_compiler-0.41.0.tar.gz"
  sha256 "f64d74f529bb939f0291ea3654485bc00fd71a88f62a92df08baefc163fe5e13"
  license "MIT"

  depends_on "cmake"
  depends_on "ninja"
  depends_on "python@3.13"

  def install
    python = formula_opt_bin("python@3.13")/"python3.13"
    virtualenv_create(libexec, python)
    system libexec/"bin/pip", "install", "--no-deps", buildpath
    bin.install_symlink libexec/"bin/clap"
  end

  test do
    assert_match "clap #{version}", shell_output("#{bin}/clap --version")
    output = shell_output("#{bin}/clap completion bash")
    assert_match "bash completion for clap", output
  end
end
