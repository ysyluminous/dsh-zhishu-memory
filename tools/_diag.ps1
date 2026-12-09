Write-Output ("PSScriptRoot=[" + $PSScriptRoot + "]")
Write-Output ("MyInvocationPath=[" + $MyInvocation.MyCommand.Path + "]")
Write-Output ("Command=[" + $MyInvocation.MyCommand + "]")
Write-Output ("PSBoundParameters=[" + ($PSBoundParameters -join ",") + "]")
